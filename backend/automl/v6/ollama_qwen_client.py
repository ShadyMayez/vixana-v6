"""V6 Isolated Ollama Transport, Model Identity Verification, and Structured Generation Client.

STEP_ID: V6-MODELING-FOUNDATION-5.3
MODE: IMPLEMENTATION

ARCHITECTURAL PRINCIPLES:
    Agent proposes.
    Deterministic system validates.
    Deterministic system executes.
    Empirical complete-OOF evidence decides.
    The agent is NEVER authoritative.

CONTRACT GUARANTEES:
1. Pure transport layer: ZERO execution authority, ZERO scientific authority.
2. Local-only transport security: strictly enforces loopback connections (127.0.0.1, localhost, ::1).
   Fails closed immediately on any unexpected remote host or HTTP redirect.
3. Subprocess & CLI prohibition: ZERO subprocess, os.system, shell, or CLI invocation.
4. Model download prohibition: ZERO model auto-download or /api/pull calls. Missing model fails closed.
5. Exact anti-substitution: verifies requested model name, tag, and SHA-256 digest against
   Foundation-5.1 ModelSelectionConfiguration. Rejects silent substitutions (e.g. qwen3, other tags).
6. Authoritative runtime discovery: queries local Ollama (/api/version, /api/tags, /api/show)
   to build frozen ModelingAgentRuntimeIdentity.
7. Structured generation request: accepts immutable Foundation-5.2 ModelingAgentPromptEnvelope;
   transmits exact prompt text without mutation; uses explicit JSON schema format for syntax assistance.
8. Generation budget enforcement: enforces timeout, token limit, and bounded payload size.
9. Response custody artifact: returns immutable ModelingAgentRawGenerationArtifact binding
   prompt_digest, runtime_identity_digest, raw_response_sha256, and separating operational telemetry.
10. Strict response parsing: all output untrusted. Rejects code injection, score claims,
    complexity claims, and digest claims.
11. Testability seam: provides clean HttpTransport protocol allowing hermetic unit tests with
    zero real network calls, plus an isolated opt-in live test suite for localhost Ollama.
"""

from __future__ import annotations

import hashlib
import json
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Mapping, Protocol, Sequence

from .canonical import canonical_bytes, canonical_digest
from .modeling_agent_identity import (
    DEFAULT_DEVELOPMENT_MODEL_DIGEST,
    DEFAULT_DEVELOPMENT_MODEL_NAME,
    ModelingAgentGenerationBudget,
    ModelingAgentGenerationConfig,
    ModelingAgentRuntimeIdentity,
    ModelMismatchError,
    ModelSelectionConfiguration,
)
from .modeling_agent_prompt import (
    MODELING_AGENT_PROMPT_PROTOCOL_VERSION,
    ModelingAgentPromptEnvelope,
)

# ============================================================================
# Central Schema Versions & Constants
# ============================================================================

MODELING_RAW_ARTIFACT_SCHEMA_VERSION = "vixana.v6.modeling-agent-raw-generation-artifact/1.0"
OLLAMA_TELEMETRY_SCHEMA_VERSION = "vixana.v6.ollama-operational-telemetry/1.0"

DEFAULT_OLLAMA_BASE_URL: str = "http://127.0.0.1:11434"
ALLOWED_LOOPBACK_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "localhost", "::1", "[::1]"})

# Default response size ceiling to prevent unbounded memory allocation
MAX_RESPONSE_BYTES_LIMIT: int = 512 * 1024  # 512 KB

# Canonical transport-level proposal schema for Ollama structured output syntax assistance
MODELING_PROPOSAL_TRANSPORT_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "proposal_id": {"type": "string"},
        "learner_id": {"type": "string"},
        "preprocessing_program_id": {"type": "string"},
        "hyperparameters": {"type": "object"},
        "deterministic_seed": {"type": "integer"},
        "rationale": {"type": "string"},
        "round_number": {"type": "integer"},
    },
    "required": [
        "proposal_id",
        "learner_id",
        "preprocessing_program_id",
        "hyperparameters",
    ],
}

# Forbidden keys in untrusted proposal payloads (cannot claim scientific authority)
FORBIDDEN_RESPONSE_KEYS: frozenset[str] = frozenset({
    "candidate_digest",
    "evaluation_digest",
    "cv_score",
    "oof_score",
    "ranking",
    "winner",
    "code",
    "command",
    "executable",
    "filesystem_path",
    "declared_complexity",
    "complexity",
    "outer_eval",
    "holdout",
})

DANGEROUS_SUBSTRINGS: tuple[str, ...] = (
    "import ",
    "eval(",
    "exec(",
    "__import__",
    "subprocess",
    "os.system",
    "sys.modules",
    "open(",
    "shutil",
    "/bin/",
    "/usr/bin",
    "rm -",
    "sudo ",
)


# ============================================================================
# 1. Typed Exception Hierarchy
# ============================================================================

class OllamaTransportError(Exception):
    """Base exception for all Ollama transport and communication failures."""


class OllamaSecurityError(OllamaTransportError):
    """Raised when transport security policy is violated (e.g. remote host, forbidden redirect)."""


class OllamaUnavailableError(OllamaTransportError):
    """Raised when the Ollama daemon cannot be reached or connected to."""


class OllamaTimeoutError(OllamaTransportError):
    """Raised when an HTTP connection or read exceeds configured budget timeout."""


class OllamaProtocolError(OllamaTransportError):
    """Raised when Ollama returns an unexpected HTTP status code or malformed protocol body."""


class ModelNotInstalledError(OllamaTransportError):
    """Raised when the configured model is not installed in the local Ollama instance."""


class StructuredGenerationError(OllamaTransportError):
    """Base exception for generation failures."""


class MalformedModelResponseError(StructuredGenerationError):
    """Raised when model returns non-JSON, empty, or structurally invalid payload."""


class GenerationBudgetExceededError(StructuredGenerationError):
    """Raised when generation exceeds allowed tokens or output byte ceiling."""


# ============================================================================
# 2. Operational Telemetry (Separated from Scientific Provenance)
# ============================================================================

@dataclass(frozen=True, slots=True)
class OllamaOperationalTelemetry:
    """Operational telemetry returned by Ollama runtime.

    CRITICAL SCIENTIFIC INVARIANT:
    These operational measurements vary across runs, machine loads, and hardware.
    They MUST NEVER enter scientific identity digests, candidate digests,
    evaluation digests, or ranking decisions.
    """

    total_duration_ns: int | None = None
    load_duration_ns: int | None = None
    prompt_eval_count: int | None = None
    prompt_eval_duration_ns: int | None = None
    eval_count: int | None = None
    eval_duration_ns: int | None = None
    round_trip_latency_sec: float | None = None
    schema_version: str = OLLAMA_TELEMETRY_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "eval_count": self.eval_count,
            "eval_duration_ns": self.eval_duration_ns,
            "load_duration_ns": self.load_duration_ns,
            "prompt_eval_count": self.prompt_eval_count,
            "prompt_eval_duration_ns": self.prompt_eval_duration_ns,
            "round_trip_latency_sec": self.round_trip_latency_sec,
            "schema_version": self.schema_version,
            "total_duration_ns": self.total_duration_ns,
        }


# ============================================================================
# 3. Raw Response Custody Artifact
# ============================================================================

@dataclass(frozen=True, slots=True)
class ModelingAgentRawGenerationArtifact:
    """Immutable response custody artifact for untrusted agent output.

    Captures complete cryptographic provenance:
    - prompt_digest: exact SHA-256 of compiled prompt from Foundation-5.2.
    - runtime_identity_digest: exact SHA-256 of physical runtime from Foundation-5.1.
    - raw_response_sha256: exact SHA-256 of unmutated model response text.
    - scientific_digest: canonical RFC-8785 digest of scientific fields only.

    Telemetry is preserved for observability but strictly excluded from scientific_digest.
    """

    prompt_digest: str
    runtime_identity_digest: str
    model_name: str
    model_digest: str
    generation_config_digest: str
    raw_response_text: str
    raw_response_sha256: str
    response_byte_length: int
    telemetry: OllamaOperationalTelemetry = field(default_factory=OllamaOperationalTelemetry)
    schema_version: str = MODELING_RAW_ARTIFACT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.prompt_digest:
            raise ValueError("prompt_digest cannot be empty")
        if not self.runtime_identity_digest:
            raise ValueError("runtime_identity_digest cannot be empty")
        if not self.model_name:
            raise ValueError("model_name cannot be empty")
        if not self.model_digest:
            raise ValueError("model_digest cannot be empty")
        if not self.raw_response_sha256:
            raise ValueError("raw_response_sha256 cannot be empty")

    def to_scientific_dict(self) -> dict[str, Any]:
        """Returns the scientific reproducibility payload EXCLUDING transient telemetry."""
        return {
            "generation_config_digest": self.generation_config_digest,
            "model_digest": self.model_digest.lower(),
            "model_name": self.model_name,
            "prompt_digest": self.prompt_digest.lower(),
            "raw_response_sha256": self.raw_response_sha256.lower(),
            "response_byte_length": self.response_byte_length,
            "runtime_identity_digest": self.runtime_identity_digest.lower(),
            "schema_version": self.schema_version,
        }

    def canonical_bytes(self) -> bytes:
        return canonical_bytes(self.to_scientific_dict())

    @property
    def scientific_digest(self) -> str:
        return canonical_digest(self.to_scientific_dict())

    def to_dict(self) -> dict[str, Any]:
        """Full representation including operational telemetry."""
        d = self.to_scientific_dict()
        d["raw_response_text"] = self.raw_response_text
        d["scientific_digest"] = self.scientific_digest
        d["telemetry"] = self.telemetry.to_dict()
        return d

    def parse_json_payload(self) -> dict[str, Any]:
        """Strictly parses the raw response text into a JSON object.

        Fails closed on non-JSON, empty text, missing transport fields,
        prohibited authority keys, or executable code strings.
        """
        raw = self.raw_response_text.strip()
        if not raw:
            raise MalformedModelResponseError("Raw response text is empty")

        try:
            data = json.loads(raw)
        except Exception as e:
            raise MalformedModelResponseError(f"Raw response is not valid JSON: {e}") from e

        if not isinstance(data, dict):
            raise MalformedModelResponseError(
                f"Model response JSON must be an object, got {type(data).__name__}"
            )

        # 1. Reject prohibited control keys (agent cannot claim authority)
        for k in data.keys():
            lower_k = str(k).lower().strip()
            if lower_k in FORBIDDEN_RESPONSE_KEYS:
                raise MalformedModelResponseError(
                    f"AUTHORITY_VIOLATION: prohibited field {k!r} present in model response"
                )

        # 2. Check required transport fields
        required_fields = ("proposal_id", "learner_id", "preprocessing_program_id", "hyperparameters")
        for req in required_fields:
            if req not in data:
                raise MalformedModelResponseError(f"Missing required transport field: {req!r}")

        if not isinstance(data["proposal_id"], str) or not data["proposal_id"].strip():
            raise MalformedModelResponseError("proposal_id must be a non-empty string")
        if not isinstance(data["learner_id"], str) or not data["learner_id"].strip():
            raise MalformedModelResponseError("learner_id must be a non-empty string")
        if not isinstance(data["preprocessing_program_id"], str) or not data["preprocessing_program_id"].strip():
            raise MalformedModelResponseError("preprocessing_program_id must be a non-empty string")
        if not isinstance(data["hyperparameters"], dict):
            raise MalformedModelResponseError("hyperparameters must be a dictionary")

        # 3. Check for dangerous executable substrings in string values
        def scan_code(obj: Any, path: str = "") -> None:
            if isinstance(obj, str):
                for token in DANGEROUS_SUBSTRINGS:
                    if token in obj:
                        raise MalformedModelResponseError(
                            f"EXECUTABLE_CODE_REJECTED: dangerous token {token!r} in {path}"
                        )
            elif isinstance(obj, dict):
                for sk, sv in obj.items():
                    if not isinstance(sk, str):
                        raise MalformedModelResponseError(f"Dict key {sk!r} must be string")
                    scan_code(sk, f"{path}.{sk}")
                    scan_code(sv, f"{path}.{sk}")
            elif isinstance(obj, (list, tuple)):
                for idx, item in enumerate(obj):
                    scan_code(item, f"{path}[{idx}]")

        scan_code(data)
        return data


# Canonical alias for compatibility
OllamaGenerationResponse = ModelingAgentRawGenerationArtifact


# ============================================================================
# 4. HTTP Transport Protocol & Standard Implementation
# ============================================================================

class HttpTransport(Protocol):
    """Protocol for sending HTTP requests, enabling hermetic test injection."""

    def request(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        body: bytes | None,
        timeout: float,
    ) -> tuple[int, Mapping[str, str], bytes]:
        """Executes an HTTP request and returns (status_code, headers, body_bytes)."""
        ...


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Fails closed on any HTTP redirect to prevent redirection attacks."""

    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        raise OllamaSecurityError(f"HTTP redirects are forbidden: attempted redirect to {newurl}")


class DefaultUrllibTransport:
    """Standard library HTTP transport enforcing loopback safety and strict redirects."""

    def __init__(self) -> None:
        self._opener = urllib.request.build_opener(_NoRedirectHandler)

    def request(
        self,
        method: str,
        url: str,
        headers: Mapping[str, str],
        body: bytes | None,
        timeout: float,
    ) -> tuple[int, Mapping[str, str], bytes]:
        req = urllib.request.Request(
            url=url,
            data=body,
            headers=dict(headers),
            method=method,
        )
        try:
            with self._opener.open(req, timeout=timeout) as resp:
                status = resp.status
                resp_headers = dict(resp.headers)
                resp_body = resp.read()
                return status, resp_headers, resp_body
        except urllib.error.HTTPError as e:
            status = e.code
            resp_headers = dict(e.headers)
            resp_body = e.read()
            return status, resp_headers, resp_body
        except urllib.error.URLError as e:
            reason = getattr(e, "reason", None)
            if isinstance(reason, (socket.timeout, TimeoutError)):
                raise OllamaTimeoutError(f"Request timed out after {timeout}s: {e}") from e
            raise OllamaUnavailableError(f"Failed to connect to Ollama daemon: {e}") from e
        except (socket.timeout, TimeoutError) as e:
            raise OllamaTimeoutError(f"Request timed out after {timeout}s: {e}") from e
        except Exception as e:
            if isinstance(e, OllamaTransportError):
                raise
            raise OllamaUnavailableError(f"Unexpected transport failure: {e}") from e


# ============================================================================
# 5. Production Ollama Qwen Client
# ============================================================================

class OllamaQwenClient:
    """Isolated, local-only client for runtime verification and structured Qwen generation.

    RESPONSIBILITIES:
    - Verifies local Ollama daemon and runtime version.
    - Discovers installed model and enforces exact model name/digest anti-substitution.
    - Captures physical runtime identity as frozen ModelingAgentRuntimeIdentity.
    - Accepts immutable ModelingAgentPromptEnvelope and generates untrusted structured output.
    - Enforces transport-level timeout, token limit, and response byte ceilings.
    - Produces immutable ModelingAgentRawGenerationArtifact with separated telemetry.

    ABSOLUTE PROHIBITIONS:
    - NEVER evaluates candidates or fits models.
    - NEVER accesses holdouts, outer_eval, or worker processes.
    - NEVER executes shell commands, subprocesses, or CLI tools.
    - NEVER calls /api/pull or downloads models automatically.
    - NEVER connects to non-loopback network addresses.
    - NEVER modifies AutoML search ranking or decides finalists.
    """

    def __init__(
        self,
        base_url: str = DEFAULT_OLLAMA_BASE_URL,
        selection_config: ModelSelectionConfiguration | None = None,
        generation_config: ModelingAgentGenerationConfig | None = None,
        budget: ModelingAgentGenerationBudget | None = None,
        transport: HttpTransport | None = None,
        transport_schema: dict[str, Any] | None = None,
    ) -> None:
        self._raw_base_url = base_url
        self._canonical_base_url = self._validate_and_canonicalize_url(base_url)
        self._selection_config = selection_config or ModelSelectionConfiguration()
        self._generation_config = generation_config or ModelingAgentGenerationConfig()
        self._budget = budget or ModelingAgentGenerationBudget()
        self._transport = transport or DefaultUrllibTransport()
        self._transport_schema = transport_schema or MODELING_PROPOSAL_TRANSPORT_JSON_SCHEMA
        self._verified_identity: ModelingAgentRuntimeIdentity | None = None

    @classmethod
    def _validate_and_canonicalize_url(cls, url: str) -> str:
        """Validates that base_url is strictly local loopback and canonicalizes it."""
        if not url or not isinstance(url, str):
            raise OllamaSecurityError("base_url must be a non-empty string")

        parsed = urllib.parse.urlparse(url.strip())
        if parsed.scheme.lower() not in ("http", "https"):
            raise OllamaSecurityError(f"Unsupported scheme {parsed.scheme!r}; must be http or https")

        hostname = (parsed.hostname or "").lower()
        if hostname not in ALLOWED_LOOPBACK_HOSTS:
            raise OllamaSecurityError(
                f"Remote host {hostname!r} is forbidden: local-only loopback transport policy enforced"
            )

        port = parsed.port or (443 if parsed.scheme.lower() == "https" else 11434 if parsed.port is None and "11434" in url else 80)
        # Canonicalize base URL: lowercase, no trailing slash
        return f"{parsed.scheme.lower()}://{hostname}:{port}".rstrip("/")

    @property
    def base_url(self) -> str:
        return self._canonical_base_url

    @property
    def canonical_base_url(self) -> str:
        return self._canonical_base_url

    @property
    def selection_config(self) -> ModelSelectionConfiguration:
        return self._selection_config

    @property
    def generation_config(self) -> ModelingAgentGenerationConfig:
        return self._generation_config

    @property
    def budget(self) -> ModelingAgentGenerationBudget:
        return self._budget

    @property
    def transport_schema(self) -> dict[str, Any]:
        return self._transport_schema

    @property
    def verified_identity(self) -> ModelingAgentRuntimeIdentity | None:
        return self._verified_identity

    # ------------------------------------------------------------------------
    # Runtime & Model Discovery
    # ------------------------------------------------------------------------

    def discover_runtime_and_model(self) -> ModelingAgentRuntimeIdentity:
        """Discovers runtime capabilities and verifies exact model anti-substitution.

        Discovery sequence:
        1. GET /api/version -> runtime version
        2. GET /api/tags -> list of installed models
        3. POST /api/show -> template, model_info, and context capacity
        4. Strict anti-substitution verification against ModelSelectionConfiguration
        """
        timeout = self._budget.per_request_timeout_sec

        # 1. GET /api/version
        version_url = f"{self._canonical_base_url}/api/version"
        status, _, body = self._transport.request(
            method="GET",
            url=version_url,
            headers={"Accept": "application/json"},
            body=None,
            timeout=timeout,
        )
        if status != 200:
            raise OllamaProtocolError(f"GET /api/version returned status {status}: {body.decode(errors='replace')}")

        try:
            version_data = json.loads(body.decode("utf-8"))
        except Exception as e:
            raise OllamaProtocolError(f"GET /api/version returned non-JSON body: {e}") from e

        if not isinstance(version_data, dict) or "version" not in version_data:
            raise OllamaProtocolError(f"GET /api/version missing 'version' field: {version_data}")

        backend_version = str(version_data["version"])

        # 2. GET /api/tags
        tags_url = f"{self._canonical_base_url}/api/tags"
        status, _, body = self._transport.request(
            method="GET",
            url=tags_url,
            headers={"Accept": "application/json"},
            body=None,
            timeout=timeout,
        )
        if status != 200:
            raise OllamaProtocolError(f"GET /api/tags returned status {status}: {body.decode(errors='replace')}")

        try:
            tags_data = json.loads(body.decode("utf-8"))
        except Exception as e:
            raise OllamaProtocolError(f"GET /api/tags returned non-JSON body: {e}") from e

        if not isinstance(tags_data, dict) or "models" not in tags_data:
            raise OllamaProtocolError(f"GET /api/tags missing 'models' list: {tags_data}")

        models_list = tags_data.get("models", [])
        if not isinstance(models_list, list):
            raise OllamaProtocolError(f"GET /api/tags 'models' is not a list: {type(models_list).__name__}")

        # Locate configured model
        target_name = self._selection_config.selected_model_name
        matched_model: dict[str, Any] | None = None
        for m in models_list:
            if isinstance(m, dict):
                m_name = m.get("name") or m.get("model")
                if m_name == target_name:
                    matched_model = m
                    break

        if matched_model is None:
            # FAIL CLOSED: Missing model != permission to download!
            raise ModelNotInstalledError(
                f"Configured model {target_name!r} is not installed in local Ollama instance. "
                f"Automatic download/pull is prohibited."
            )

        model_digest = str(matched_model.get("digest", "")).strip()
        if not model_digest:
            raise OllamaProtocolError(f"Discovered model {target_name!r} has empty digest")

        details = matched_model.get("details", {})
        model_format = details.get("format") if isinstance(details, dict) else None
        model_family = details.get("family") if isinstance(details, dict) else None
        parameter_size = details.get("parameter_size") if isinstance(details, dict) else None
        quantization_level = details.get("quantization_level") if isinstance(details, dict) else None

        # 3. POST /api/show
        show_url = f"{self._canonical_base_url}/api/show"
        show_req_body = json.dumps({"model": target_name}).encode("utf-8")
        status, _, body = self._transport.request(
            method="POST",
            url=show_url,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            body=show_req_body,
            timeout=timeout,
        )
        if status != 200:
            raise OllamaProtocolError(f"POST /api/show returned status {status}: {body.decode(errors='replace')}")

        try:
            show_data = json.loads(body.decode("utf-8"))
        except Exception as e:
            raise OllamaProtocolError(f"POST /api/show returned non-JSON body: {e}") from e

        if not isinstance(show_data, dict):
            raise OllamaProtocolError(f"POST /api/show returned non-dict payload: {show_data}")

        template_str = show_data.get("template")
        model_template_digest: str | None = None
        if isinstance(template_str, str) and template_str.strip():
            model_template_digest = hashlib.sha256(template_str.encode("utf-8")).hexdigest()

        # Extract context length from model_info if present
        model_info = show_data.get("model_info", {})
        model_context_capacity = 32768  # Architectural default
        if isinstance(model_info, dict):
            for k, v in model_info.items():
                if "context_length" in k.lower() and isinstance(v, int) and v > 0:
                    model_context_capacity = v
                    break

        # Invariant check: effective_context_limit cannot exceed model_context_capacity
        if self._generation_config.effective_context_limit > model_context_capacity:
            raise ValueError(
                f"Requested effective_context_limit ({self._generation_config.effective_context_limit}) "
                f"exceeds discovered model_context_capacity ({model_context_capacity})"
            )

        # 4. Construct Runtime Identity
        identity = ModelingAgentRuntimeIdentity(
            backend_name="ollama",
            backend_version=backend_version,
            canonical_backend_base_url=self._canonical_base_url,
            model_name=target_name,
            model_digest=model_digest,
            model_format=str(model_format) if model_format else None,
            model_family=str(model_family) if model_family else None,
            parameter_size=str(parameter_size) if parameter_size else None,
            quantization_level=str(quantization_level) if quantization_level else None,
            model_context_capacity=model_context_capacity,
            effective_context_limit=self._generation_config.effective_context_limit,
            tokenizer_metadata_digest=None,
            model_template_digest=model_template_digest,
            generation_config=self._generation_config,
        )

        # 5. Strict Anti-Substitution Validation
        self._selection_config.validate_runtime_identity(identity)

        self._verified_identity = identity
        return identity

    def get_or_discover_identity(self) -> ModelingAgentRuntimeIdentity:
        """Returns cached runtime identity or performs discovery."""
        if self._verified_identity is None:
            return self.discover_runtime_and_model()
        return self._verified_identity

    # ------------------------------------------------------------------------
    # Structured Generation
    # ------------------------------------------------------------------------

    def generate(self, envelope: ModelingAgentPromptEnvelope) -> ModelingAgentRawGenerationArtifact:
        """Submits an immutable prompt envelope and returns untrusted raw response evidence.

        Args:
            envelope: Immutable prompt envelope compiled by ModelingAgentPromptCompiler.

        Returns:
            ModelingAgentRawGenerationArtifact containing exact unmutated output and digests.

        Raises:
            TypeError: If envelope is not an instance of ModelingAgentPromptEnvelope.
            ModelNotInstalledError: If model is not installed.
            ModelMismatchError: On model name or digest mismatch.
            OllamaTimeoutError: On HTTP read/connection timeout.
            OllamaProtocolError: On non-200 HTTP response or malformed protocol.
            MalformedModelResponseError: On missing or empty model response text.
            GenerationBudgetExceededError: On response exceeding byte limits.
        """
        if not isinstance(envelope, ModelingAgentPromptEnvelope):
            raise TypeError(
                f"envelope must be an instance of ModelingAgentPromptEnvelope, got {type(envelope).__name__}"
            )

        # 1. Ensure runtime identity is verified
        identity = self.get_or_discover_identity()
        self._selection_config.validate_runtime_identity(identity)

        # 2. Build generate request payload
        num_predict = min(self._generation_config.num_predict, self._budget.max_generated_tokens)
        payload: dict[str, Any] = {
            "model": identity.model_name,
            "prompt": envelope.full_prompt_text,
            "stream": False,
            "format": self._transport_schema,
            "options": {
                "temperature": self._generation_config.temperature,
                "top_p": self._generation_config.top_p,
                "seed": self._generation_config.seed,
                "num_predict": num_predict,
                "num_ctx": self._generation_config.effective_context_limit,
            },
        }

        req_bytes = json.dumps(payload).encode("utf-8")
        gen_url = f"{self._canonical_base_url}/api/generate"
        timeout = self._budget.per_request_timeout_sec

        # 3. Execute HTTP request
        status, _, resp_body = self._transport.request(
            method="POST",
            url=gen_url,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            body=req_bytes,
            timeout=timeout,
        )

        # 4. Check response status and size bounds
        if len(resp_body) > MAX_RESPONSE_BYTES_LIMIT:
            raise GenerationBudgetExceededError(
                f"Response body length ({len(resp_body)} bytes) exceeded budget ceiling ({MAX_RESPONSE_BYTES_LIMIT} bytes)"
            )

        if status != 200:
            raise OllamaProtocolError(
                f"POST /api/generate returned status {status}: {resp_body.decode(errors='replace')}"
            )

        # 5. Parse Ollama protocol payload
        try:
            resp_json = json.loads(resp_body.decode("utf-8"))
        except Exception as e:
            raise OllamaProtocolError(f"POST /api/generate returned non-JSON payload: {e}") from e

        if not isinstance(resp_json, dict):
            raise OllamaProtocolError(f"POST /api/generate returned non-dict payload: {resp_json}")

        if "response" not in resp_json:
            raise MalformedModelResponseError("Ollama generate response missing 'response' field")

        if resp_json.get("model") != identity.model_name:
            raise ModelMismatchError(
                f"Generate response model {resp_json.get('model')!r} does not match verified model {identity.model_name!r}"
            )
        if resp_json.get("done") is not True:
            raise OllamaProtocolError("Non-streaming generation did not report completion (done=true)")

        raw_response_text = resp_json["response"]
        if not isinstance(raw_response_text, str):
            raise MalformedModelResponseError(
                f"Ollama 'response' field must be a string, got {type(raw_response_text).__name__}"
            )

        raw_bytes = raw_response_text.encode("utf-8")
        if len(raw_bytes) > MAX_RESPONSE_BYTES_LIMIT:
            raise GenerationBudgetExceededError(
                f"Raw response text bytes ({len(raw_bytes)}) exceeded ceiling ({MAX_RESPONSE_BYTES_LIMIT})"
            )

        raw_sha256 = hashlib.sha256(raw_bytes).hexdigest()

        # 6. Extract operational telemetry
        telemetry = OllamaOperationalTelemetry(
            total_duration_ns=resp_json.get("total_duration"),
            load_duration_ns=resp_json.get("load_duration"),
            prompt_eval_count=resp_json.get("prompt_eval_count"),
            prompt_eval_duration_ns=resp_json.get("prompt_eval_duration"),
            eval_count=resp_json.get("eval_count"),
            eval_duration_ns=resp_json.get("eval_duration"),
            round_trip_latency_sec=None,  # Populated optionally by caller
        )

        # 7. Construct and return immutable artifact
        return ModelingAgentRawGenerationArtifact(
            prompt_digest=envelope.prompt_digest,
            runtime_identity_digest=identity.identity_digest,
            model_name=identity.model_name,
            model_digest=identity.model_digest,
            generation_config_digest=identity.generation_config.config_digest,
            raw_response_text=raw_response_text,
            raw_response_sha256=raw_sha256,
            response_byte_length=len(raw_bytes),
            telemetry=telemetry,
        )
