"""V6 Modeling Agent Runtime Identity, Generation Budget, and Deterministic Contracts.

STEP_ID: V6-MODELING-FOUNDATION-5.1
MODE: IMPLEMENTATION

ARCHITECTURAL PRINCIPLES:
    Agent proposes.
    Deterministic system validates.
    Deterministic system executes.
    Empirical OOF evidence decides.
    The agent is NEVER authoritative.

CONTRACT GUARANTEES:
1. Frozen canonical ModelingAgentRuntimeIdentity captures exact physical inference runtime.
2. Distinct separation between advertised model_context_capacity and effective_context_limit.
3. ModelingAgentGenerationConfig with deterministic defaults (temperature=0.0, top_p=1.0, seed=42).
4. ModelingAgentGenerationBudget enforcing timeouts, tokens, and rounds (max_correction_rounds=3).
5. Canonical RFC 8785 serialization and SHA-256 digest computation; rejects NaN/Infinity.
6. NO observation timestamps, run durations, or filesystem paths in identity.
7. ModelSelectionConfiguration supports development defaults without automatic silent switching.
8. Zero network calls, zero Ollama daemon probing, zero subprocesses in this step.

LICENSING & MODEL SELECTION ARCHITECTURAL NOTE:
Model selection in Vixana V6 is fully configurable.
The default development model 'qwen2.5-coder:3b-instruct-q4_K_M' is the current
development and shadow-evaluation target, chosen for CPU execution speed, low memory
footprint, and JSON instruction-following accuracy.
Release/production default model selection is NOT finalized in Foundation-5.1.
No licensing policy logic is hardcoded into runtime code.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping, Sequence

from .canonical import CanonicalizationError, canonical_bytes, canonical_digest, to_primitive

# Authoritative correction round ceiling from Foundation-4
MAX_AGENT_CORRECTION_ROUNDS: int = 3

# ============================================================================
# Central Schema Versions & Constants
# ============================================================================

MODELING_AGENT_RUNTIME_IDENTITY_SCHEMA_VERSION = "vixana.v6.modeling-agent-runtime-identity/1.0"
MODELING_AGENT_GENERATION_CONFIG_SCHEMA_VERSION = "vixana.v6.modeling-agent-generation-config/1.0"
MODELING_AGENT_GENERATION_BUDGET_SCHEMA_VERSION = "vixana.v6.modeling-agent-generation-budget/1.0"
MODEL_SELECTION_CONFIG_SCHEMA_VERSION = "vixana.v6.model-selection-config/1.0"

# Development target defaults (verified in local environment)
DEFAULT_DEVELOPMENT_MODEL_NAME = "qwen2.5-coder:3b-instruct-q4_K_M"
DEFAULT_DEVELOPMENT_MODEL_DIGEST = "f72c60cabf6237b07f6e632b2c48d533cef25eda2efbd34bed21c5e9c01e6225"

# Supported alternate models for later integration (NO automatic substitution)
SUPPORTED_MODEL_NAMES: tuple[str, ...] = (
    "qwen2.5-coder:3b-instruct-q4_K_M",
    "qwen3:4b-q4_K_M",
    "qwen2.5-coder:7b-instruct-q4_K_M",
)


# ============================================================================
# 1. Deterministic Generation Configuration
# ============================================================================

@dataclass(frozen=True, slots=True)
class ModelingAgentGenerationConfig:
    """Frozen, deterministic generation settings requested for Modeling Agent inference.

    NOTE ON REPRODUCIBILITY:
    These settings represent the exact generation parameters passed to the inference backend.
    While temperature=0.0 and seed=42 request maximal reproducibility, they do NOT guarantee
    bitwise bit-for-bit equality across differing hardware or backend driver versions.
    Instead, they form an immutable part of scientific provenance.
    """

    temperature: float = 0.0
    top_p: float = 1.0
    seed: int = 42
    num_predict: int = 1024
    stream: bool = False
    effective_context_limit: int = 4096
    schema_version: str = MODELING_AGENT_GENERATION_CONFIG_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not math.isfinite(self.temperature):
            raise ValueError(f"temperature must be finite float, got: {self.temperature}")
        if self.temperature < 0.0:
            raise ValueError(f"temperature must be non-negative, got: {self.temperature}")

        if not math.isfinite(self.top_p):
            raise ValueError(f"top_p must be finite float, got: {self.top_p}")
        if not (0.0 < self.top_p <= 1.0):
            raise ValueError(f"top_p must be in (0.0, 1.0], got: {self.top_p}")

        if self.seed < 0:
            raise ValueError(f"seed must be non-negative, got: {self.seed}")

        if self.num_predict <= 0:
            raise ValueError(f"num_predict must be positive integer, got: {self.num_predict}")

        if self.effective_context_limit <= 0:
            raise ValueError(f"effective_context_limit must be positive integer, got: {self.effective_context_limit}")

        if not self.schema_version:
            raise ValueError("schema_version cannot be empty")

    def to_dict(self) -> dict[str, Any]:
        """Returns stable, primitive dictionary representation for canonicalization."""
        return {
            "effective_context_limit": self.effective_context_limit,
            "num_predict": self.num_predict,
            "schema_version": self.schema_version,
            "seed": self.seed,
            "stream": self.stream,
            "temperature": self.temperature,
            "top_p": self.top_p,
        }

    def canonical_bytes(self) -> bytes:
        return canonical_bytes(self.to_dict())

    @property
    def config_digest(self) -> str:
        return canonical_digest(self.to_dict())


# ============================================================================
# 2. Generation Budget & Limits
# ============================================================================

@dataclass(frozen=True, slots=True)
class ModelingAgentGenerationBudget:
    """Frozen resource and invocation limits for a Modeling Agent proposal session.

    CRITICAL ARCHITECTURAL INVARIANT:
    `HARD_SCIENTIFIC_STOP` (split custody breach, OOF coverage failure, digest corruption)
    is CATEGORICALLY EXCLUDED from retry budgets.
    Only recoverable agent proposal/model failures may consume retry rounds.
    """

    per_request_timeout_sec: float = 30.0
    max_generated_tokens: int = 1024
    max_correction_rounds: int = MAX_AGENT_CORRECTION_ROUNDS
    max_requests_per_session: int = 5
    schema_version: str = MODELING_AGENT_GENERATION_BUDGET_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not math.isfinite(self.per_request_timeout_sec):
            raise ValueError(f"per_request_timeout_sec must be finite float, got: {self.per_request_timeout_sec}")
        if self.per_request_timeout_sec <= 0.0:
            raise ValueError(f"per_request_timeout_sec must be positive, got: {self.per_request_timeout_sec}")

        if self.max_generated_tokens <= 0:
            raise ValueError(f"max_generated_tokens must be positive integer, got: {self.max_generated_tokens}")

        if self.max_correction_rounds <= 0:
            raise ValueError(f"max_correction_rounds must be positive integer, got: {self.max_correction_rounds}")
        if self.max_correction_rounds > MAX_AGENT_CORRECTION_ROUNDS:
            raise ValueError(
                f"max_correction_rounds ({self.max_correction_rounds}) cannot exceed "
                f"authoritative boundary ceiling MAX_AGENT_CORRECTION_ROUNDS ({MAX_AGENT_CORRECTION_ROUNDS})"
            )

        if self.max_requests_per_session <= 0:
            raise ValueError(f"max_requests_per_session must be positive integer, got: {self.max_requests_per_session}")

        if not self.schema_version:
            raise ValueError("schema_version cannot be empty")

    def to_dict(self) -> dict[str, Any]:
        return {
            "max_correction_rounds": self.max_correction_rounds,
            "max_generated_tokens": self.max_generated_tokens,
            "max_requests_per_session": self.max_requests_per_session,
            "per_request_timeout_sec": self.per_request_timeout_sec,
            "schema_version": self.schema_version,
        }

    def canonical_bytes(self) -> bytes:
        return canonical_bytes(self.to_dict())

    @property
    def budget_digest(self) -> str:
        return canonical_digest(self.to_dict())


# ============================================================================
# 3. Canonical Modeling Agent Runtime Identity
# ============================================================================

_HEX_DIGEST_PATTERN = re.compile(r"^[0-9a-fA-F]{12,64}$")


@dataclass(frozen=True, slots=True)
class ModelingAgentRuntimeIdentity:
    """Frozen, canonical specification of the physical inference runtime for reproducibility.

    REPRESENTATION CONTRACT:
    - Immutable and serializable into RFC 8785 canonical bytes.
    - Explicitly separates model_context_capacity (hardware/architecture limit)
      from effective_context_limit (the requested num_ctx).
    - Excludes transient observation data (timestamps, latency, memory usage).
    - Excludes filesystem paths or host process identifiers.
    - Tokenizer and template identities must NOT be fabricated; they are digests
      of actual canonical metadata when exposed by the backend, or None.
    """

    backend_name: str
    backend_version: str
    canonical_backend_base_url: str
    model_name: str
    model_digest: str
    model_format: str | None = None
    model_family: str | None = None
    parameter_size: str | None = None
    quantization_level: str | None = None
    model_context_capacity: int = 32768
    effective_context_limit: int = 4096
    tokenizer_metadata_digest: str | None = None
    model_template_digest: str | None = None
    generation_config: ModelingAgentGenerationConfig = field(default_factory=ModelingAgentGenerationConfig)
    schema_version: str = MODELING_AGENT_RUNTIME_IDENTITY_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.backend_name or not self.backend_name.strip():
            raise ValueError("backend_name cannot be empty")
        if not self.backend_version or not self.backend_version.strip():
            raise ValueError("backend_version cannot be empty")
        if not self.canonical_backend_base_url or not self.canonical_backend_base_url.strip():
            raise ValueError("canonical_backend_base_url cannot be empty")

        if not self.model_name or not self.model_name.strip():
            raise ValueError("model_name cannot be empty")
        if not self.model_digest or not self.model_digest.strip():
            raise ValueError("model_digest cannot be empty")
        if not _HEX_DIGEST_PATTERN.match(self.model_digest):
            raise ValueError(f"model_digest must be hex string (12-64 chars), got: {self.model_digest!r}")

        if self.model_context_capacity <= 0:
            raise ValueError(f"model_context_capacity must be positive integer, got: {self.model_context_capacity}")
        if self.effective_context_limit <= 0:
            raise ValueError(f"effective_context_limit must be positive integer, got: {self.effective_context_limit}")
        if self.effective_context_limit > self.model_context_capacity:
            raise ValueError(
                f"effective_context_limit ({self.effective_context_limit}) cannot exceed "
                f"model_context_capacity ({self.model_context_capacity})"
            )

        if self.tokenizer_metadata_digest is not None:
            if not _HEX_DIGEST_PATTERN.match(self.tokenizer_metadata_digest):
                raise ValueError(
                    f"tokenizer_metadata_digest must be hex string, got: {self.tokenizer_metadata_digest!r}"
                )

        if self.model_template_digest is not None:
            if not _HEX_DIGEST_PATTERN.match(self.model_template_digest):
                raise ValueError(f"model_template_digest must be hex string, got: {self.model_template_digest!r}")

        if not self.schema_version:
            raise ValueError("schema_version cannot be empty")

        # Invariant: Generation config context limit must match effective_context_limit
        if self.generation_config.effective_context_limit != self.effective_context_limit:
            raise ValueError(
                f"effective_context_limit mismatch between identity ({self.effective_context_limit}) "
                f"and generation_config ({self.generation_config.effective_context_limit})"
            )

    def to_dict(self) -> dict[str, Any]:
        """Produces canonical JSON-serializable dictionary."""
        return {
            "backend_name": self.backend_name,
            "backend_version": self.backend_version,
            "canonical_backend_base_url": self.canonical_backend_base_url,
            "effective_context_limit": self.effective_context_limit,
            "generation_config": self.generation_config.to_dict(),
            "model_context_capacity": self.model_context_capacity,
            "model_digest": self.model_digest.lower(),
            "model_family": self.model_family,
            "model_format": self.model_format,
            "model_name": self.model_name,
            "model_template_digest": self.model_template_digest.lower() if self.model_template_digest else None,
            "parameter_size": self.parameter_size,
            "quantization_level": self.quantization_level,
            "schema_version": self.schema_version,
            "tokenizer_metadata_digest": self.tokenizer_metadata_digest.lower() if self.tokenizer_metadata_digest else None,
        }

    def canonical_bytes(self) -> bytes:
        return canonical_bytes(self.to_dict())

    @property
    def identity_digest(self) -> str:
        return canonical_digest(self.to_dict())


# ============================================================================
# 4. Model Selection Configuration
# ============================================================================

class ModelMismatchError(ValueError):
    """Raised when runtime model does not match configured expectation."""


@dataclass(frozen=True, slots=True)
class ModelSelectionConfiguration:
    """Configures model targeting without automatic silent substitution.

    CRITICAL RULE:
    If the discovered runtime does not match selected_model_name (or expected_model_digest),
    an explicit ModelMismatchError is raised.
    Vixana NEVER silently substitutes a different model under the hood.
    """

    selected_model_name: str = DEFAULT_DEVELOPMENT_MODEL_NAME
    expected_model_digest: str | None = DEFAULT_DEVELOPMENT_MODEL_DIGEST
    allow_unverified_digest: bool = False
    schema_version: str = MODEL_SELECTION_CONFIG_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.selected_model_name or not self.selected_model_name.strip():
            raise ValueError("selected_model_name cannot be empty")
        if not self.schema_version:
            raise ValueError("schema_version cannot be empty")

    def validate_runtime_identity(self, identity: ModelingAgentRuntimeIdentity) -> None:
        """Validates that a physical runtime identity strictly satisfies this configuration.

        Raises:
            ModelMismatchError: On any model name or digest mismatch.
        """
        if identity.model_name != self.selected_model_name:
            raise ModelMismatchError(
                f"Configured model {self.selected_model_name!r} does not match runtime {identity.model_name!r}. "
                f"Automatic model substitution is forbidden."
            )

        if self.expected_model_digest is not None and not self.allow_unverified_digest:
            exp = self.expected_model_digest.lower()
            act = identity.model_digest.lower()
            if not act.startswith(exp) and not exp.startswith(act):
                raise ModelMismatchError(
                    f"Configured model digest {self.expected_model_digest!r} does not match runtime {identity.model_digest!r}. "
                    f"Automatic model substitution is forbidden."
                )

    def to_dict(self) -> dict[str, Any]:
        return {
            "allow_unverified_digest": self.allow_unverified_digest,
            "expected_model_digest": self.expected_model_digest,
            "schema_version": self.schema_version,
            "selected_model_name": self.selected_model_name,
        }

    def canonical_bytes(self) -> bytes:
        return canonical_bytes(self.to_dict())

    @property
    def config_digest(self) -> str:
        return canonical_digest(self.to_dict())
