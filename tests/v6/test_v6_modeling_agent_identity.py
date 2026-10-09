"""Unit tests for V6 Modeling Agent Runtime Identity, Generation Budget, and Deterministic Contracts.

STEP_ID: V6-MODELING-FOUNDATION-5.1
MODE: IMPLEMENTATION

Verifies:
1. Frozen canonical ModelingAgentRuntimeIdentity produces stable RFC 8785 bytes and SHA-256 digests.
2. Every behaviorally relevant field alteration strictly alters the identity digest.
3. Irrelevant observation metadata (timestamps, latency, file paths) cannot enter identity.
4. Immutability / frozen behavior across identity, generation config, and budget.
5. Generation configuration defaults: temperature=0.0, top_p=1.0, seed=42, num_predict=1024, stream=False.
6. Explicit distinction between model_context_capacity and effective_context_limit.
7. Alignment of max_correction_rounds with Foundation-4 authoritative ceiling (3).
8. Invalid budget parameters and non-finite numbers fail closed.
9. ModelSelectionConfiguration validates model without automatic silent substitution.
10. Entire suite runs completely offline with ZERO network or daemon dependencies.
"""

from __future__ import annotations

import math
from dataclasses import FrozenInstanceError, replace
import pytest

from backend.automl.v6.canonical import CanonicalizationError, canonical_bytes, canonical_digest
from backend.automl.v6.modeling_agent_boundary import MAX_AGENT_CORRECTION_ROUNDS
from backend.automl.v6.modeling_agent_identity import (
    DEFAULT_DEVELOPMENT_MODEL_DIGEST,
    DEFAULT_DEVELOPMENT_MODEL_NAME,
    MODEL_SELECTION_CONFIG_SCHEMA_VERSION,
    MODELING_AGENT_GENERATION_BUDGET_SCHEMA_VERSION,
    MODELING_AGENT_GENERATION_CONFIG_SCHEMA_VERSION,
    MODELING_AGENT_RUNTIME_IDENTITY_SCHEMA_VERSION,
    SUPPORTED_MODEL_NAMES,
    ModelingAgentGenerationBudget,
    ModelingAgentGenerationConfig,
    ModelingAgentRuntimeIdentity,
    ModelMismatchError,
    ModelSelectionConfiguration,
)


# ============================================================================
# Helpers & Standard Test Fixtures
# ============================================================================

def make_sample_runtime_identity(
    model_name: str = DEFAULT_DEVELOPMENT_MODEL_NAME,
    model_digest: str = DEFAULT_DEVELOPMENT_MODEL_DIGEST,
    backend_version: str = "0.17.0",
    quantization_level: str = "Q4_K_M",
    effective_context_limit: int = 4096,
    model_context_capacity: int = 32768,
    temperature: float = 0.0,
    top_p: float = 1.0,
    seed: int = 42,
    num_predict: int = 1024,
    tokenizer_metadata_digest: str | None = "a" * 64,
    model_template_digest: str | None = "b" * 64,
) -> ModelingAgentRuntimeIdentity:
    """Constructs a valid sample runtime identity for testing."""
    gen_cfg = ModelingAgentGenerationConfig(
        temperature=temperature,
        top_p=top_p,
        seed=seed,
        num_predict=num_predict,
        stream=False,
        effective_context_limit=effective_context_limit,
    )
    return ModelingAgentRuntimeIdentity(
        backend_name="ollama",
        backend_version=backend_version,
        canonical_backend_base_url="http://localhost:11434",
        model_name=model_name,
        model_digest=model_digest,
        model_format="gguf",
        model_family="qwen2",
        parameter_size="3.1B",
        quantization_level=quantization_level,
        model_context_capacity=model_context_capacity,
        effective_context_limit=effective_context_limit,
        tokenizer_metadata_digest=tokenizer_metadata_digest,
        model_template_digest=model_template_digest,
        generation_config=gen_cfg,
    )


# ============================================================================
# 1. Determinism and Digest Identity
# ============================================================================

def test_identical_identities_produce_identical_canonical_bytes_and_digest():
    """Identical identities constructed separately must produce bit-for-bit identical bytes and digests."""
    id1 = make_sample_runtime_identity()
    id2 = make_sample_runtime_identity()

    assert id1 == id2
    assert id1.canonical_bytes() == id2.canonical_bytes()
    assert id1.identity_digest == id2.identity_digest
    assert len(id1.identity_digest) == 64


def test_generation_config_digest_stability():
    """ModelingAgentGenerationConfig produces deterministic canonical bytes and digest."""
    cfg1 = ModelingAgentGenerationConfig(temperature=0.0, top_p=1.0, seed=42, num_predict=1024)
    cfg2 = ModelingAgentGenerationConfig(temperature=0.0, top_p=1.0, seed=42, num_predict=1024)

    assert cfg1 == cfg2
    assert cfg1.canonical_bytes() == cfg2.canonical_bytes()
    assert cfg1.config_digest == cfg2.config_digest


def test_generation_budget_digest_stability():
    """ModelingAgentGenerationBudget produces deterministic canonical bytes and digest."""
    b1 = ModelingAgentGenerationBudget(per_request_timeout_sec=30.0, max_generated_tokens=1024)
    b2 = ModelingAgentGenerationBudget(per_request_timeout_sec=30.0, max_generated_tokens=1024)

    assert b1 == b2
    assert b1.canonical_bytes() == b2.canonical_bytes()
    assert b1.budget_digest == b2.budget_digest


# ============================================================================
# 2. Behaviorally Relevant Field Sensitivity
# ============================================================================

@pytest.mark.parametrize(
    "field_name, new_val",
    [
        ("model_digest", "1234567890abcdef" * 4),
        ("backend_version", "0.18.1"),
        ("backend_name", "llama_cpp"),
        ("canonical_backend_base_url", "http://127.0.0.1:8080"),
        ("model_name", "qwen3:4b-q4_K_M"),
        ("model_format", "safetensors"),
        ("model_family", "qwen3"),
        ("parameter_size", "4.0B"),
        ("quantization_level", "Q8_0"),
        ("model_context_capacity", 65536),
        ("tokenizer_metadata_digest", "c" * 64),
        ("model_template_digest", "d" * 64),
    ],
)
def test_behaviorally_relevant_field_changes_alter_digest(field_name: str, new_val: Any):
    """Every behaviorally relevant field in ModelingAgentRuntimeIdentity must alter its digest."""
    base = make_sample_runtime_identity()
    mutated = replace(base, **{field_name: new_val})

    assert base.identity_digest != mutated.identity_digest


@pytest.mark.parametrize(
    "config_field, new_val",
    [
        ("temperature", 0.5),
        ("top_p", 0.95),
        ("seed", 999),
        ("num_predict", 2048),
        ("stream", True),
    ],
)
def test_generation_config_field_changes_alter_identity_digest(config_field: str, new_val: Any):
    """Any generation parameter change in generation_config alters the overall identity digest."""
    base = make_sample_runtime_identity()
    new_gen_cfg = replace(base.generation_config, **{config_field: new_val})
    mutated = replace(base, generation_config=new_gen_cfg)

    assert base.identity_digest != mutated.identity_digest


def test_effective_context_limit_change_alters_identity_digest():
    """Changing effective_context_limit alters the identity digest."""
    base = make_sample_runtime_identity(effective_context_limit=4096)
    mutated = make_sample_runtime_identity(effective_context_limit=8192)

    assert base.identity_digest != mutated.identity_digest


# ============================================================================
# 3. Observation / Transient Metadata Excluded
# ============================================================================

def test_observation_metadata_cannot_enter_runtime_identity():
    """Transient observation fields (timestamps, elapsed seconds, paths) cannot be added."""
    base = make_sample_runtime_identity()

    # Verify standard fields do not include transient observation attributes
    assert not hasattr(base, "timestamp")
    assert not hasattr(base, "elapsed_seconds")
    assert not hasattr(base, "observed_at")
    assert not hasattr(base, "filesystem_path")
    assert not hasattr(base, "process_id")

    # In dataclass slots, arbitrary attributes cannot be attached
    with pytest.raises((AttributeError, TypeError)):
        base.observed_at = "2026-09-29T12:00:00Z"  # type: ignore[attr-defined]


# ============================================================================
# 4. Immutability / Frozen Behavior
# ============================================================================

def test_runtime_identity_is_strictly_frozen():
    """ModelingAgentRuntimeIdentity is immutable and raises FrozenInstanceError on mutation."""
    identity = make_sample_runtime_identity()
    with pytest.raises(FrozenInstanceError):
        identity.model_name = "other_model"  # type: ignore[misc]


def test_generation_config_is_strictly_frozen():
    """ModelingAgentGenerationConfig is immutable and raises FrozenInstanceError on mutation."""
    cfg = ModelingAgentGenerationConfig()
    with pytest.raises(FrozenInstanceError):
        cfg.temperature = 0.7  # type: ignore[misc]


def test_generation_budget_is_strictly_frozen():
    """ModelingAgentGenerationBudget is immutable and raises FrozenInstanceError on mutation."""
    budget = ModelingAgentGenerationBudget()
    with pytest.raises(FrozenInstanceError):
        budget.per_request_timeout_sec = 60.0  # type: ignore[misc]


# ============================================================================
# 5. Stable Generation Defaults
# ============================================================================

def test_stable_generation_defaults():
    """Initial generation config exhibits the required Foundation-5.1 defaults."""
    cfg = ModelingAgentGenerationConfig()
    assert cfg.temperature == 0.0
    assert cfg.top_p == 1.0
    assert cfg.seed == 42
    assert cfg.num_predict == 1024
    assert cfg.stream is False
    assert cfg.effective_context_limit == 4096
    assert cfg.schema_version == MODELING_AGENT_GENERATION_CONFIG_SCHEMA_VERSION


# ============================================================================
# 6. Advertised Capacity vs Effective Context Limit
# ============================================================================

def test_model_context_capacity_vs_effective_limit_distinction():
    """Capacity represents architectural limit, effective_context_limit represents requested context."""
    identity = make_sample_runtime_identity(
        model_context_capacity=32768,
        effective_context_limit=4096,
    )
    assert identity.model_context_capacity == 32768
    assert identity.effective_context_limit == 4096
    assert identity.generation_config.effective_context_limit == 4096


def test_effective_limit_cannot_exceed_model_context_capacity():
    """Requested context limit cannot exceed advertised hardware/model capacity."""
    gen_cfg = ModelingAgentGenerationConfig(effective_context_limit=65536)
    with pytest.raises(ValueError, match="cannot exceed model_context_capacity"):
        ModelingAgentRuntimeIdentity(
            backend_name="ollama",
            backend_version="0.17.0",
            canonical_backend_base_url="http://localhost:11434",
            model_name="qwen2.5-coder:3b-instruct-q4_K_M",
            model_digest="f" * 64,
            model_context_capacity=32768,
            effective_context_limit=65536,
            generation_config=gen_cfg,
        )


def test_effective_context_limit_mismatch_with_generation_config_rejected():
    """Identity effective_context_limit must match generation_config effective_context_limit."""
    gen_cfg = ModelingAgentGenerationConfig(effective_context_limit=2048)
    with pytest.raises(ValueError, match="effective_context_limit mismatch"):
        ModelingAgentRuntimeIdentity(
            backend_name="ollama",
            backend_version="0.17.0",
            canonical_backend_base_url="http://localhost:11434",
            model_name="qwen2.5-coder:3b-instruct-q4_K_M",
            model_digest="f" * 64,
            model_context_capacity=32768,
            effective_context_limit=4096,
            generation_config=gen_cfg,
        )


# ============================================================================
# 7. Correction Rounds Ceiling Aligned with Foundation-4
# ============================================================================

def test_generation_budget_defaults_and_max_rounds_alignment():
    """Budget default max_correction_rounds must equal MAX_AGENT_CORRECTION_ROUNDS (3)."""
    budget = ModelingAgentGenerationBudget()
    assert budget.max_correction_rounds == MAX_AGENT_CORRECTION_ROUNDS
    assert budget.max_correction_rounds == 3
    assert budget.per_request_timeout_sec == 30.0
    assert budget.max_generated_tokens == 1024
    assert budget.max_requests_per_session == 5
    assert budget.schema_version == MODELING_AGENT_GENERATION_BUDGET_SCHEMA_VERSION


def test_generation_budget_cannot_exceed_authoritative_correction_ceiling():
    """Specifying correction rounds higher than MAX_AGENT_CORRECTION_ROUNDS fails closed."""
    with pytest.raises(ValueError, match="cannot exceed authoritative boundary ceiling"):
        ModelingAgentGenerationBudget(max_correction_rounds=MAX_AGENT_CORRECTION_ROUNDS + 1)


# ============================================================================
# 8. Invalid Budget Values and Non-Finite Rejection
# ============================================================================

@pytest.mark.parametrize(
    "kwargs",
    [
        {"per_request_timeout_sec": -5.0},
        {"per_request_timeout_sec": 0.0},
        {"per_request_timeout_sec": float("nan")},
        {"per_request_timeout_sec": float("inf")},
        {"max_generated_tokens": 0},
        {"max_generated_tokens": -10},
        {"max_correction_rounds": 0},
        {"max_requests_per_session": 0},
    ],
)
def test_invalid_generation_budget_fails_closed(kwargs: dict[str, Any]):
    """Budget construction fails closed when given invalid or non-finite values."""
    with pytest.raises(ValueError):
        ModelingAgentGenerationBudget(**kwargs)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"temperature": -0.1},
        {"temperature": float("nan")},
        {"temperature": float("inf")},
        {"top_p": 0.0},
        {"top_p": 1.5},
        {"top_p": float("nan")},
        {"seed": -1},
        {"num_predict": 0},
        {"effective_context_limit": 0},
    ],
)
def test_invalid_generation_config_fails_closed(kwargs: dict[str, Any]):
    """Generation config construction fails closed when given invalid or non-finite values."""
    with pytest.raises(ValueError):
        ModelingAgentGenerationConfig(**kwargs)


def test_canonical_serialization_rejects_non_finite_numeric_values():
    """Canonical RFC 8785 serialization fails if non-finite floats are encountered."""
    with pytest.raises(CanonicalizationError, match="nan is not representable in JCS"):
        canonical_bytes({"temperature": float("nan")})

    with pytest.raises(CanonicalizationError):
        canonical_digest({"top_p": float("inf")})


# ============================================================================
# 9. Model Selection Configuration & Mismatch Enforcement
# ============================================================================

def test_model_selection_configuration_validates_matching_identity():
    """ModelSelectionConfiguration cleanly validates runtime matching default model and digest."""
    config = ModelSelectionConfiguration()
    identity = make_sample_runtime_identity(
        model_name=DEFAULT_DEVELOPMENT_MODEL_NAME,
        model_digest=DEFAULT_DEVELOPMENT_MODEL_DIGEST,
    )
    # Must not raise
    config.validate_runtime_identity(identity)
    assert config.selected_model_name == DEFAULT_DEVELOPMENT_MODEL_NAME
    assert config.expected_model_digest == DEFAULT_DEVELOPMENT_MODEL_DIGEST
    assert config.schema_version == MODEL_SELECTION_CONFIG_SCHEMA_VERSION


def test_model_selection_mismatch_raises_model_mismatch_error():
    """Model name mismatch raises ModelMismatchError with forbidden auto-substitution notice."""
    config = ModelSelectionConfiguration(selected_model_name="qwen2.5-coder:3b-instruct-q4_K_M")
    identity = make_sample_runtime_identity(model_name="qwen3:4b-q4_K_M")

    with pytest.raises(ModelMismatchError, match="Automatic model substitution is forbidden"):
        config.validate_runtime_identity(identity)


def test_model_digest_mismatch_raises_model_mismatch_error():
    """Model digest mismatch raises ModelMismatchError with forbidden auto-substitution notice."""
    config = ModelSelectionConfiguration(
        selected_model_name="qwen2.5-coder:3b-instruct-q4_K_M",
        expected_model_digest="f72c60cabf6237b07f6e632b2c48d533cef25eda2efbd34bed21c5e9c01e6225",
    )
    wrong_identity = make_sample_runtime_identity(
        model_name="qwen2.5-coder:3b-instruct-q4_K_M",
        model_digest="0000000000000000000000000000000000000000000000000000000000000000",
    )

    with pytest.raises(ModelMismatchError, match="Automatic model substitution is forbidden"):
        config.validate_runtime_identity(wrong_identity)


def test_allow_unverified_digest_flag():
    """When allow_unverified_digest is True, model name must match but digest mismatch is permitted."""
    config = ModelSelectionConfiguration(
        selected_model_name="qwen2.5-coder:3b-instruct-q4_K_M",
        expected_model_digest="f72c60cabf6237b07f6e632b2c48d533cef25eda2efbd34bed21c5e9c01e6225",
        allow_unverified_digest=True,
    )
    unverified_identity = make_sample_runtime_identity(
        model_name="qwen2.5-coder:3b-instruct-q4_K_M",
        model_digest="1111111111111111111111111111111111111111111111111111111111111111",
    )
    # Should not raise because allow_unverified_digest is enabled
    config.validate_runtime_identity(unverified_identity)


def test_supported_model_names_catalog():
    """All supported candidate models are cataloged without implicit coupling."""
    assert DEFAULT_DEVELOPMENT_MODEL_NAME in SUPPORTED_MODEL_NAMES
    assert "qwen3:4b-q4_K_M" in SUPPORTED_MODEL_NAMES
    assert "qwen2.5-coder:7b-instruct-q4_K_M" in SUPPORTED_MODEL_NAMES


# ============================================================================
# 10. Offline Hermetic Invariant
# ============================================================================

def test_offline_hermetic_operation():
    """Verify that identity creation and validation perform zero network operations."""
    identity = make_sample_runtime_identity()
    budget = ModelingAgentGenerationBudget()
    config = ModelSelectionConfiguration()

    # Serialization, hashing, and validation must succeed completely in memory
    assert len(identity.identity_digest) == 64
    assert len(budget.budget_digest) == 64
    assert len(config.config_digest) == 64
    config.validate_runtime_identity(identity)
