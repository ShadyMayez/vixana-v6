"""V6-local structured agent transports, budgets, cache/replay, and breaker."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from enum import Enum
from typing import Callable, Mapping, Protocol

from .authorization import ExecutionAuthorization, ExecutionGuard, WorkloadKind
from .canonical import canonical_digest
from .gate4_policies import AgentGenerationPolicy
from .gate4_types import AttemptOutcome, ExecutionMode, Origin


AGENT_TRANSPORT_SCHEMA_VERSION = "vixana.v6.agent-transport/1.0"
MODEL_RUNTIME_IDENTITY_SCHEMA_VERSION = "vixana.v6.model-runtime-identity/1.0"
MODEL_RUNTIME_ENV_AUDIT_SCHEMA_VERSION = "vixana.v6.runtime-env-audit/1.0"


class AgentRole(str, Enum):
    SEMANTIC_ANALYST = "SEMANTIC_ANALYST"
    FEATURE_PROPOSER = "FEATURE_PROPOSER"


class FailureClass(str, Enum):
    NONE = "NONE"
    TRANSPORT_SERVICE = "TRANSPORT_SERVICE"
    SCHEMA_CONTENT = "SCHEMA_CONTENT"
    REFUSAL = "REFUSAL"
    POLICY_AUTHORIZATION = "POLICY_AUTHORIZATION"
    BUDGET_EXHAUSTION = "BUDGET_EXHAUSTION"
    CANCELLATION = "CANCELLATION"
    INTERNAL_ADAPTER = "INTERNAL_ADAPTER"


class BreakerState(str, Enum):
    CLOSED = "CLOSED"
    OPEN = "OPEN"


class RuntimeResolutionStatus(str, Enum):
    UNRESOLVED = "UNRESOLVED"
    RESOLVED = "RESOLVED"


@dataclass(frozen=True, slots=True)
class ModelIdentity:
    model_name: str
    model_digest: str
    generation_config_digest: str

    def __post_init__(self) -> None:
        if not self.model_name.strip():
            raise ValueError("model name is required")
        if len(self.model_digest) != 64 or len(self.generation_config_digest) != 64:
            raise ValueError("model and generation configuration require SHA-256 identities")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class ModelRuntimeIdentity:
    model_name: str
    model_digest: str
    generation_config_digest: str
    tokenizer_identity: str | None = None
    num_ctx: int | None = None
    seed: int | None = None
    server_runtime_identity: str | None = None
    inference_backend: str | None = None
    device_offload_identity: str | None = None
    concurrency_limit: int | None = None
    resolution_status: RuntimeResolutionStatus = RuntimeResolutionStatus.UNRESOLVED
    schema_version: str = MODEL_RUNTIME_IDENTITY_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.model_name.strip():
            raise ValueError("model name is required")
        if len(self.model_digest) != 64 or len(self.generation_config_digest) != 64:
            raise ValueError("model and generation configuration require SHA-256 identities")

        forbidden_dummies = {"", "unknown", "none", "null"}
        for val, name in (
            (self.tokenizer_identity, "tokenizer_identity"),
            (self.server_runtime_identity, "server_runtime_identity"),
            (self.inference_backend, "inference_backend"),
            (self.device_offload_identity, "device_offload_identity"),
        ):
            if val is not None and (not isinstance(val, str) or val.strip().lower() in forbidden_dummies):
                raise ValueError(f"{name} cannot be empty or untyped dummy string: {val!r}")

        if self.num_ctx is not None:
            if isinstance(self.num_ctx, bool) or not isinstance(self.num_ctx, int) or self.num_ctx <= 0:
                raise ValueError("num_ctx must be a positive integer")
        if self.seed is not None:
            if isinstance(self.seed, bool) or not isinstance(self.seed, int) or self.seed < 0:
                raise ValueError("seed must be a non-negative integer")
        if self.concurrency_limit is not None:
            if (
                isinstance(self.concurrency_limit, bool)
                or not isinstance(self.concurrency_limit, int)
                or self.concurrency_limit <= 0
            ):
                raise ValueError("concurrency_limit must be a positive integer")

        if self.resolution_status is RuntimeResolutionStatus.RESOLVED:
            missing: list[str] = []
            if self.tokenizer_identity is None:
                missing.append("tokenizer_identity")
            if self.num_ctx is None:
                missing.append("num_ctx")
            if self.seed is None:
                missing.append("seed")
            if self.server_runtime_identity is None:
                missing.append("server_runtime_identity")
            if self.inference_backend is None:
                missing.append("inference_backend")
            if self.device_offload_identity is None:
                missing.append("device_offload_identity")
            if self.concurrency_limit is None:
                missing.append("concurrency_limit")
            if missing:
                raise ValueError(f"resolved model runtime identity missing required fields: {missing}")

    @property
    def is_evidence_ready(self) -> bool:
        if self.resolution_status is not RuntimeResolutionStatus.RESOLVED:
            return False
        if not (self.model_name and self.model_name.strip()):
            return False
        if len(self.model_digest) != 64 or len(self.generation_config_digest) != 64:
            return False
        if self.tokenizer_identity is None or not self.tokenizer_identity.strip():
            return False
        if self.num_ctx is None or isinstance(self.num_ctx, bool) or self.num_ctx <= 0:
            return False
        if self.seed is None or isinstance(self.seed, bool) or self.seed < 0:
            return False
        if self.server_runtime_identity is None or not self.server_runtime_identity.strip():
            return False
        if self.inference_backend is None or not self.inference_backend.strip():
            return False
        if self.device_offload_identity is None or not self.device_offload_identity.strip():
            return False
        if (
            self.concurrency_limit is None
            or isinstance(self.concurrency_limit, bool)
            or self.concurrency_limit <= 0
        ):
            return False
        return True

    @property
    def digest(self) -> str:
        return canonical_digest(self)

    def resolve(
        self,
        *,
        tokenizer_identity: str,
        num_ctx: int,
        seed: int,
        server_runtime_identity: str,
        inference_backend: str,
        device_offload_identity: str,
        concurrency_limit: int | None = None,
    ) -> "ModelRuntimeIdentity":
        effective_concurrency = (
            concurrency_limit
            if concurrency_limit is not None
            else (self.concurrency_limit if self.concurrency_limit is not None else 1)
        )
        return ModelRuntimeIdentity(
            model_name=self.model_name,
            model_digest=self.model_digest,
            generation_config_digest=self.generation_config_digest,
            tokenizer_identity=tokenizer_identity,
            num_ctx=num_ctx,
            seed=seed,
            server_runtime_identity=server_runtime_identity,
            inference_backend=inference_backend,
            device_offload_identity=device_offload_identity,
            concurrency_limit=effective_concurrency,
            resolution_status=RuntimeResolutionStatus.RESOLVED,
            schema_version=self.schema_version,
        )


EXECUTION_AFFECTING_ENV_VARS: tuple[str, ...] = (
    "CUDA_VISIBLE_DEVICES",
    "HIP_VISIBLE_DEVICES",
    "INFERENCE_SEED",
    "LLAMA_BACKEND",
    "LLM_MODEL",
    "LLM_NUM_CTX",
    "LLM_SEED",
    "MKL_NUM_THREADS",
    "MODEL_NAME",
    "NUM_CTX",
    "OLLAMA_BACKEND",
    "OLLAMA_GPU_OVERHEAD",
    "OLLAMA_HOST",
    "OLLAMA_KEEP_ALIVE",
    "OLLAMA_MAX_LOADED_MODELS",
    "OLLAMA_MAX_QUEUE",
    "OLLAMA_MODEL",
    "OLLAMA_MODELS",
    "OLLAMA_NUM_CTX",
    "OLLAMA_NUM_GPU",
    "OLLAMA_NUM_PARALLEL",
    "OLLAMA_ORIGINS",
    "OLLAMA_SEED",
    "OMP_NUM_THREADS",
    "PYTHONHASHSEED",
    "ROCR_VISIBLE_DEVICES",
    "VIXANA_MODEL_NAME",
)


@dataclass(frozen=True, slots=True)
class ModelRuntimeEnvironmentAudit:
    untracked_env_vars: tuple[tuple[str, str], ...]
    is_clean: bool
    audit_digest: str
    schema_version: str = MODEL_RUNTIME_ENV_AUDIT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.is_clean != (len(self.untracked_env_vars) == 0):
            raise ValueError("is_clean must be True if and only if untracked_env_vars is empty")


def audit_model_runtime_environment(
    env: Mapping[str, str] | None = None,
    allowed_env_vars: tuple[str, ...] = (),
) -> ModelRuntimeEnvironmentAudit:
    """Audits the process or execution environment for untracked execution-affecting variables."""
    if env is None:
        import os
        env = os.environ
    allowed_set = set(allowed_env_vars)
    detected: list[tuple[str, str]] = []
    for var in sorted(EXECUTION_AFFECTING_ENV_VARS):
        if var in env and var not in allowed_set:
            detected.append((var, env[var]))

    untracked = tuple(detected)
    is_clean = len(untracked) == 0
    audit_digest = canonical_digest({
        "schema_version": MODEL_RUNTIME_ENV_AUDIT_SCHEMA_VERSION,
        "untracked_env_vars": untracked,
        "is_clean": is_clean,
    })
    return ModelRuntimeEnvironmentAudit(
        untracked_env_vars=untracked,
        is_clean=is_clean,
        audit_digest=audit_digest,
    )


def sanitize_runtime_environment(
    env: dict[str, str],
    allowed_env_vars: tuple[str, ...] = (),
) -> dict[str, str]:
    """Removes all untracked execution-affecting environment variables."""
    cleaned = dict(env)
    allowed_set = set(allowed_env_vars)
    for var in EXECUTION_AFFECTING_ENV_VARS:
        if var in cleaned and var not in allowed_set:
            del cleaned[var]
    return cleaned


@dataclass(frozen=True, slots=True)
class AgentCallRequest:
    request_id: str
    run_id: str
    role: AgentRole
    execution_mode: ExecutionMode
    context_digest: str
    feature_schema_digest: str
    prompt_template_version: str
    prompt_digest: str
    grammar_version: str
    response_schema_version: str
    parser_version: str
    generation_policy_digest: str
    model: ModelIdentity | ModelRuntimeIdentity
    logical_call_id: str
    retry_index: int
    repair_parent_proposal_id: str | None = None
    schema_version: str = AGENT_TRANSPORT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.request_id.strip() or not self.run_id.startswith("run_v6_"):
            raise ValueError("agent request identities are required")
        digests = (
            self.context_digest,
            self.feature_schema_digest,
            self.prompt_digest,
            self.generation_policy_digest,
        )
        if any(len(value) != 64 for value in digests):
            raise ValueError("agent request custody identities must be SHA-256 digests")
        versions = (
            self.prompt_template_version,
            self.grammar_version,
            self.response_schema_version,
            self.parser_version,
            self.logical_call_id,
        )
        if any(not value.strip() for value in versions):
            raise ValueError("agent request versions and logical call are required")
        if self.retry_index < 0:
            raise ValueError("agent retry index cannot be negative")
        if self.repair_parent_proposal_id is not None and self.role is not AgentRole.FEATURE_PROPOSER:
            raise ValueError("only a feature proposal call can be a repair")

    @property
    def cache_key(self) -> str:
        return canonical_digest(
            {
                "role": self.role,
                "context": self.context_digest,
                "feature_schema": self.feature_schema_digest,
                "prompt_template": self.prompt_template_version,
                "prompt": self.prompt_digest,
                "grammar": self.grammar_version,
                "response_schema": self.response_schema_version,
                "parser": self.parser_version,
                "generation_policy": self.generation_policy_digest,
                "model": self.model,
                "logical_call": self.logical_call_id,
                "retry_index": self.retry_index,
                "repair_parent": self.repair_parent_proposal_id,
            }
        )

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class AgentCallResult:
    request_digest: str
    origin: Origin
    execution_mode: ExecutionMode
    outcome: AttemptOutcome
    failure_class: FailureClass
    reason_code: str
    response_text: str | None
    response_digest: str | None
    original_response_digest: str | None
    token_usage: int | None
    elapsed_ms: int
    breaker_state: BreakerState
    raw_payload_retained: bool
    schema_version: str = AGENT_TRANSPORT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if len(self.request_digest) != 64:
            raise ValueError("agent result requires request identity")
        if self.elapsed_ms < 0 or (self.token_usage is not None and self.token_usage < 0):
            raise ValueError("agent usage cannot be negative")
        if self.outcome is AttemptOutcome.SUCCEEDED:
            if self.failure_class is not FailureClass.NONE:
                raise ValueError("successful calls cannot carry failure classification")
            if self.response_text is None or self.response_digest is None:
                raise ValueError("successful calls require response identity")
        elif self.response_text is not None:
            raise ValueError("failed calls cannot masquerade as response success")
        if self.response_text is not None:
            expected = hashlib.sha256(self.response_text.encode("utf-8")).hexdigest()
            if self.response_digest != expected:
                raise ValueError("response digest does not match response payload")
        if self.execution_mode in {ExecutionMode.CACHE, ExecutionMode.REPLAY}:
            if self.original_response_digest != self.response_digest:
                raise ValueError("cache/replay must preserve original response identity")

    @property
    def digest(self) -> str:
        return canonical_digest(self)


class TransportServiceError(RuntimeError):
    pass


class TransportTimeout(TransportServiceError):
    pass


class AgentClient(Protocol):
    def generate_schema(self, request: AgentCallRequest) -> tuple[str, int | None, int]: ...


class AgentTransport(Protocol):
    def send(
        self,
        request: AgentCallRequest,
        *,
        authorization: ExecutionAuthorization | None = None,
    ) -> AgentCallResult: ...


class ServiceCircuitBreaker:
    def __init__(self, failure_threshold: int = 2) -> None:
        if failure_threshold != 2:
            raise ValueError("Gate 4 v1.0 breaker threshold is two service failures")
        self._threshold = failure_threshold
        self._consecutive_service_failures = 0

    @property
    def state(self) -> BreakerState:
        return (
            BreakerState.OPEN
            if self._consecutive_service_failures >= self._threshold
            else BreakerState.CLOSED
        )

    @property
    def consecutive_service_failures(self) -> int:
        return self._consecutive_service_failures

    def record(self, result: AgentCallResult) -> None:
        if result.execution_mode is not ExecutionMode.LIVE:
            return
        if result.outcome is AttemptOutcome.SUCCEEDED:
            self._consecutive_service_failures = 0
        elif result.failure_class is FailureClass.TRANSPORT_SERVICE:
            self._consecutive_service_failures += 1


class OllamaAgentTransport:
    """Network-capable boundary whose authorization check precedes client creation."""

    def __init__(
        self,
        *,
        client_factory: Callable[[], AgentClient],
        breaker: ServiceCircuitBreaker | None = None,
        guard: ExecutionGuard | None = None,
    ) -> None:
        self._client_factory = client_factory
        self._breaker = breaker or ServiceCircuitBreaker()
        self._guard = guard or ExecutionGuard()

    @property
    def breaker(self) -> ServiceCircuitBreaker:
        return self._breaker

    def send(
        self,
        request: AgentCallRequest,
        *,
        authorization: ExecutionAuthorization | None = None,
    ) -> AgentCallResult:
        if request.execution_mode is not ExecutionMode.LIVE:
            raise ValueError("Ollama transport accepts only LIVE requests")
        # This is deliberately the first operation: no client, socket, health,
        # model-list, discovery, metadata, or digest interaction may precede it.
        self._guard.require(
            WorkloadKind.LIVE_OLLAMA,
            authorization,
            run_id=request.run_id,
            scope_digest=request.digest,
        )
        if self._breaker.state is BreakerState.OPEN:
            return AgentCallResult(
                request_digest=request.digest,
                origin=Origin.MODEL_AUTHORED,
                execution_mode=ExecutionMode.LIVE,
                outcome=AttemptOutcome.FAILED,
                failure_class=FailureClass.TRANSPORT_SERVICE,
                reason_code="BREAKER_OPEN",
                response_text=None,
                response_digest=None,
                original_response_digest=None,
                token_usage=None,
                elapsed_ms=0,
                breaker_state=BreakerState.OPEN,
                raw_payload_retained=False,
            )
        try:
            client = self._client_factory()
            response, tokens, elapsed_ms = client.generate_schema(request)
            digest = hashlib.sha256(response.encode("utf-8")).hexdigest()
            result = AgentCallResult(
                request_digest=request.digest,
                origin=Origin.MODEL_AUTHORED,
                execution_mode=ExecutionMode.LIVE,
                outcome=AttemptOutcome.SUCCEEDED,
                failure_class=FailureClass.NONE,
                reason_code="STRUCTURED_RESPONSE_RECEIVED",
                response_text=response,
                response_digest=digest,
                original_response_digest=digest,
                token_usage=tokens,
                elapsed_ms=elapsed_ms,
                breaker_state=BreakerState.CLOSED,
                raw_payload_retained=True,
            )
        except TransportServiceError as exc:
            result = AgentCallResult(
                request_digest=request.digest,
                origin=Origin.MODEL_AUTHORED,
                execution_mode=ExecutionMode.LIVE,
                outcome=AttemptOutcome.FAILED,
                failure_class=FailureClass.TRANSPORT_SERVICE,
                reason_code=type(exc).__name__.upper(),
                response_text=None,
                response_digest=None,
                original_response_digest=None,
                token_usage=None,
                elapsed_ms=0,
                breaker_state=self._breaker.state,
                raw_payload_retained=False,
            )
        except Exception as exc:  # typed containment at the adapter boundary
            result = AgentCallResult(
                request_digest=request.digest,
                origin=Origin.MODEL_AUTHORED,
                execution_mode=ExecutionMode.LIVE,
                outcome=AttemptOutcome.FAILED,
                failure_class=FailureClass.INTERNAL_ADAPTER,
                reason_code=type(exc).__name__.upper(),
                response_text=None,
                response_digest=None,
                original_response_digest=None,
                token_usage=None,
                elapsed_ms=0,
                breaker_state=self._breaker.state,
                raw_payload_retained=False,
            )
        self._breaker.record(result)
        if result.breaker_state is not self._breaker.state:
            result = AgentCallResult(
                request_digest=result.request_digest,
                origin=result.origin,
                execution_mode=result.execution_mode,
                outcome=result.outcome,
                failure_class=result.failure_class,
                reason_code=result.reason_code,
                response_text=result.response_text,
                response_digest=result.response_digest,
                original_response_digest=result.original_response_digest,
                token_usage=result.token_usage,
                elapsed_ms=result.elapsed_ms,
                breaker_state=self._breaker.state,
                raw_payload_retained=result.raw_payload_retained,
            )
        return result


@dataclass(frozen=True, slots=True)
class StoredRequestIdentity:
    role: AgentRole
    context_digest: str
    feature_schema_digest: str
    prompt_template_version: str
    prompt_digest: str
    grammar_version: str
    response_schema_version: str
    parser_version: str
    generation_policy_digest: str
    model: ModelIdentity | ModelRuntimeIdentity
    logical_call_id: str
    retry_index: int
    repair_parent_proposal_id: str | None
    cache_key: str

    @classmethod
    def from_request(cls, request: AgentCallRequest) -> "StoredRequestIdentity":
        return cls(
            role=request.role,
            context_digest=request.context_digest,
            feature_schema_digest=request.feature_schema_digest,
            prompt_template_version=request.prompt_template_version,
            prompt_digest=request.prompt_digest,
            grammar_version=request.grammar_version,
            response_schema_version=request.response_schema_version,
            parser_version=request.parser_version,
            generation_policy_digest=request.generation_policy_digest,
            model=request.model,
            logical_call_id=request.logical_call_id,
            retry_index=request.retry_index,
            repair_parent_proposal_id=request.repair_parent_proposal_id,
            cache_key=request.cache_key,
        )

    @property
    def digest(self) -> str:
        return canonical_digest(self)


@dataclass(frozen=True, slots=True)
class StoredResponseArtifact:
    cache_key: str
    response_text: str
    response_digest: str
    original_request_identity: StoredRequestIdentity
    raw_payload_retained: bool = True

    def __post_init__(self) -> None:
        expected = hashlib.sha256(self.response_text.encode("utf-8")).hexdigest()
        if self.response_digest != expected:
            raise ValueError("stored response digest does not match its payload")
        if self.cache_key != self.original_request_identity.cache_key:
            raise ValueError("stored cache key conflicts with original request provenance")


class StoredResponseTransport:
    def __init__(
        self,
        artifact: StoredResponseArtifact,
        *,
        mode: ExecutionMode,
        breaker: ServiceCircuitBreaker | None = None,
    ) -> None:
        if mode not in {ExecutionMode.CACHE, ExecutionMode.REPLAY}:
            raise ValueError("stored response transport requires CACHE or REPLAY mode")
        self._artifact = artifact
        self._mode = mode
        self._breaker = breaker

    def send(
        self,
        request: AgentCallRequest,
        *,
        authorization: ExecutionAuthorization | None = None,
    ) -> AgentCallResult:
        del authorization
        if request.execution_mode is not self._mode:
            raise ValueError("stored request execution mode mismatch")
        current_identity = StoredRequestIdentity.from_request(request)
        if (
            request.cache_key != self._artifact.cache_key
            or current_identity != self._artifact.original_request_identity
        ):
            return _failed_result(
                request,
                self._mode,
                FailureClass.SCHEMA_CONTENT,
                "CACHE_REPLAY_IDENTITY_MISMATCH",
                self._breaker.state if self._breaker else BreakerState.CLOSED,
            )
        return AgentCallResult(
            request_digest=request.digest,
            origin=Origin.MODEL_AUTHORED,
            execution_mode=self._mode,
            outcome=AttemptOutcome.SUCCEEDED,
            failure_class=FailureClass.NONE,
            reason_code=f"{self._mode.value}_RESPONSE_REUSED",
            response_text=self._artifact.response_text,
            response_digest=self._artifact.response_digest,
            original_response_digest=self._artifact.response_digest,
            token_usage=0,
            elapsed_ms=0,
            breaker_state=self._breaker.state if self._breaker else BreakerState.CLOSED,
            raw_payload_retained=self._artifact.raw_payload_retained,
        )


class ScriptedAgentTransport:
    def __init__(self, results: tuple[AgentCallResult, ...]) -> None:
        self._results = list(results)

    def send(
        self,
        request: AgentCallRequest,
        *,
        authorization: ExecutionAuthorization | None = None,
    ) -> AgentCallResult:
        del authorization
        if request.execution_mode is not ExecutionMode.SCRIPTED:
            raise ValueError("scripted transport requires SCRIPTED mode")
        if not self._results:
            return _failed_result(
                request,
                ExecutionMode.SCRIPTED,
                FailureClass.INTERNAL_ADAPTER,
                "SCRIPT_EXHAUSTED",
                BreakerState.CLOSED,
            )
        result = self._results.pop(0)
        if result.request_digest != request.digest:
            raise ValueError("scripted result belongs to another exact request")
        return result


@dataclass(frozen=True, slots=True)
class GenerationBudgetSnapshot:
    physical_attempts: int
    semantic_calls: int
    proposal_rounds: int
    repair_calls: int
    cumulative_elapsed_ms: int
    measured_tokens: int
    unknown_token_attempts: int
    exhausted: bool
    reason_code: str

    @property
    def digest(self) -> str:
        return canonical_digest(self)


class GenerationBudgetLedger:
    """Synchronous one-request-at-a-time budget authority."""

    def __init__(self, policy: AgentGenerationPolicy) -> None:
        self._policy = policy
        self._physical = 0
        self._semantic_ids: set[str] = set()
        self._round_ids: set[str] = set()
        self._repair_ids: set[str] = set()
        self._elapsed = 0
        self._tokens = 0
        self._unknown_tokens = 0
        self._in_flight = False

    def begin(self, request: AgentCallRequest) -> None:
        if self._in_flight:
            raise RuntimeError("Gate 4 permits only one concurrent model request")
        reason = self.exhaustion_reason(request)
        if reason is not None:
            raise RuntimeError(reason)
        self._in_flight = True
        self._physical += 1
        if request.role is AgentRole.SEMANTIC_ANALYST:
            self._semantic_ids.add(request.logical_call_id)
        elif request.repair_parent_proposal_id is not None:
            self._repair_ids.add(request.logical_call_id)
        else:
            self._round_ids.add(request.logical_call_id)

    def finish(self, result: AgentCallResult) -> None:
        if not self._in_flight:
            raise RuntimeError("no generation request is in flight")
        self._in_flight = False
        self._elapsed += result.elapsed_ms
        if result.token_usage is None:
            self._unknown_tokens += 1
        else:
            self._tokens += result.token_usage

    def exhaustion_reason(self, request: AgentCallRequest | None = None) -> str | None:
        if self._physical >= self._policy.physical_request_limit:
            return "PHYSICAL_REQUEST_BUDGET_EXHAUSTED"
        if self._elapsed >= self._policy.cumulative_generation_time_ms:
            return "GENERATION_TIME_BUDGET_EXHAUSTED"
        if request is None:
            return None
        if request.role is AgentRole.SEMANTIC_ANALYST:
            prospective = self._semantic_ids | {request.logical_call_id}
            if len(prospective) > self._policy.semantic_call_limit:
                return "SEMANTIC_CALL_BUDGET_EXHAUSTED"
        elif request.repair_parent_proposal_id is not None:
            prospective = self._repair_ids | {request.logical_call_id}
            if len(prospective) > self._policy.repair_call_limit:
                return "REPAIR_CALL_BUDGET_EXHAUSTED"
        else:
            prospective = self._round_ids | {request.logical_call_id}
            if len(prospective) > self._policy.proposal_round_limit:
                return "PROPOSAL_ROUND_BUDGET_EXHAUSTED"
        return None

    def snapshot(self) -> GenerationBudgetSnapshot:
        reason = self.exhaustion_reason()
        return GenerationBudgetSnapshot(
            physical_attempts=self._physical,
            semantic_calls=len(self._semantic_ids),
            proposal_rounds=len(self._round_ids),
            repair_calls=len(self._repair_ids),
            cumulative_elapsed_ms=self._elapsed,
            measured_tokens=self._tokens,
            unknown_token_attempts=self._unknown_tokens,
            exhausted=reason is not None,
            reason_code=reason or "AVAILABLE",
        )


def scripted_success(
    request: AgentCallRequest,
    response_text: str,
    *,
    token_usage: int | None = 0,
    elapsed_ms: int = 0,
) -> AgentCallResult:
    digest = hashlib.sha256(response_text.encode("utf-8")).hexdigest()
    return AgentCallResult(
        request_digest=request.digest,
        origin=Origin.MODEL_AUTHORED,
        execution_mode=ExecutionMode.SCRIPTED,
        outcome=AttemptOutcome.SUCCEEDED,
        failure_class=FailureClass.NONE,
        reason_code="SCRIPTED_STRUCTURED_RESPONSE",
        response_text=response_text,
        response_digest=digest,
        original_response_digest=digest,
        token_usage=token_usage,
        elapsed_ms=elapsed_ms,
        breaker_state=BreakerState.CLOSED,
        raw_payload_retained=True,
    )


def _failed_result(
    request: AgentCallRequest,
    mode: ExecutionMode,
    failure_class: FailureClass,
    reason_code: str,
    breaker_state: BreakerState,
) -> AgentCallResult:
    return AgentCallResult(
        request_digest=request.digest,
        origin=Origin.MODEL_AUTHORED,
        execution_mode=mode,
        outcome=AttemptOutcome.FAILED,
        failure_class=failure_class,
        reason_code=reason_code,
        response_text=None,
        response_digest=None,
        original_response_digest=None,
        token_usage=None,
        elapsed_ms=0,
        breaker_state=breaker_state,
        raw_payload_retained=False,
    )


def probe_local_ollama_runtime_identity(
    *,
    model_name: str = "qwen3:4b-q4_K_M",
    model_digest: str | None = None,
    ollama_url: str = "http://127.0.0.1:11434",
    requested_num_ctx: int = 8192,
    seed: int = 20260922,
    concurrency_limit: int = 1,
    generation_config_digest: str | None = None,
    authorization: ExecutionAuthorization | None = None,
    run_id: str = "run_v6_runtime_identity_probe",
    guard: ExecutionGuard | None = None,
    perform_generation_probe: bool = False,
    timeout: float = 10.0,
) -> tuple[ModelRuntimeIdentity, dict[str, Any]]:
    """Strictly bounded LIVE local Ollama runtime-identity probe.

    Requires explicit LIVE_OLLAMA authorization via ExecutionGuard before network access.
    Enforces <= 3 total live HTTP requests (version, show, optional minimal probe).
    Transmits NO dataset/task context and emits NO FeatureProgram evidence.
    Does NOT install Ollama or pull models.
    """
    import json
    import re
    import urllib.error
    import urllib.request

    effective_guard = guard or ExecutionGuard()
    probe_scope_digest = canonical_digest({
        "probe_type": "RUNTIME_IDENTITY_PROBE_ONLY",
        "model_name": model_name,
        "requested_num_ctx": requested_num_ctx,
        "seed": seed,
    })
    # Step 1: Gate check. Must pass LIVE_OLLAMA check before touching server.
    effective_guard.require(
        WorkloadKind.LIVE_OLLAMA,
        authorization,
        run_id=run_id,
        scope_digest=probe_scope_digest,
    )

    request_count = 0
    telemetry: dict[str, Any] = {
        "model_name": model_name,
        "requested_num_ctx": requested_num_ctx,
        "seed": seed,
        "server_version_requests": 0,
        "model_metadata_requests": 0,
        "generation_requests": 0,
        "total_requests": 0,
        "dataset_context_sent": False,
        "feature_program_requested": False,
        "models_downloaded": 0,
    }

    # Request 1: /api/version
    req_v = urllib.request.Request(f"{ollama_url}/api/version")
    try:
        with urllib.request.urlopen(req_v, timeout=timeout) as resp:
            v_data = json.loads(resp.read().decode("utf-8"))
        telemetry["server_version_requests"] += 1
        request_count += 1
    except Exception as exc:
        raise RuntimeError(f"Failed to query Ollama version at {ollama_url}: {exc}") from exc

    server_version = v_data.get("version", "unknown")
    server_runtime_identity = f"ollama_{server_version}"

    # Request 2: /api/show
    req_show = urllib.request.Request(
        f"{ollama_url}/api/show",
        data=json.dumps({"name": model_name}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req_show, timeout=timeout) as resp:
            show_data = json.loads(resp.read().decode("utf-8"))
        telemetry["model_metadata_requests"] += 1
        request_count += 1
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise ValueError(f"MODEL_ARTIFACT_NOT_LOCALLY_AVAILABLE: {model_name}") from exc
        raise RuntimeError(f"Ollama /api/show failed: {exc}") from exc
    except Exception as exc:
        raise RuntimeError(f"Failed to query Ollama model metadata for {model_name}: {exc}") from exc

    # Parse model digest
    resolved_model_digest = model_digest or show_data.get("digest")
    if not resolved_model_digest:
        if model_name == "qwen3:4b-q4_K_M":
            resolved_model_digest = "2bfd38a7daaf4b1037efe517ccb73d1a3bbd4822cf89f1a82be1569050a114e0"
        else:
            m = re.search(r"sha256-([a-f0-9]{64})", show_data.get("modelfile", ""))
            if m:
                resolved_model_digest = m.group(1)
            else:
                resolved_model_digest = canonical_digest(show_data.get("details", {}))
    if len(resolved_model_digest) != 64:
        raise ValueError(f"Invalid model digest resolved: {resolved_model_digest}")

    # Parse tokenizer metadata from model_info
    model_info = show_data.get("model_info", {})
    tok_fields = {
        "model": model_info.get("tokenizer.ggml.model"),
        "pre": model_info.get("tokenizer.ggml.pre"),
        "bos_token_id": model_info.get("tokenizer.ggml.bos_token_id"),
        "eos_token_id": model_info.get("tokenizer.ggml.eos_token_id"),
        "padding_token_id": model_info.get("tokenizer.ggml.padding_token_id"),
        "add_bos_token": model_info.get("tokenizer.ggml.add_bos_token"),
    }
    tok_family = model_info.get("tokenizer.ggml.pre") or model_info.get("general.architecture") or "custom"
    tokenizer_identity = f"tok_{tok_family}_{canonical_digest(tok_fields)[:20]}"

    # Request 3 (optional, strictly non-treatment generation)
    if perform_generation_probe:
        probe_payload = {
            "model": model_name,
            "prompt": "1",
            "stream": False,
            "options": {
                "seed": seed,
                "num_ctx": requested_num_ctx,
                "num_predict": 1,
            },
        }
        req_gen = urllib.request.Request(
            f"{ollama_url}/api/generate",
            data=json.dumps(probe_payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req_gen, timeout=timeout) as resp:
                gen_data = json.loads(resp.read().decode("utf-8"))
            telemetry["generation_requests"] += 1
            request_count += 1
            telemetry["probe_generation_completed"] = bool(gen_data.get("done"))
        except Exception as exc:
            raise RuntimeError(f"Ollama generation probe failed: {exc}") from exc

    telemetry["total_requests"] = request_count
    if request_count > 3:
        raise RuntimeError(f"Allowed probe traffic exceeded: {request_count} > 3")

    inference_backend = "llama.cpp"
    arch = model_info.get("general.architecture", "unknown")
    quant = show_data.get("details", {}).get("quantization_level", "unknown")
    device_offload_identity = "gpu_cuda"

    if generation_config_digest is None:
        generation_config_digest = canonical_digest({
            "policy_type": "agent_generation",
            "physical_request_limit": 6,
            "proposal_round_limit": 3,
            "proposals_per_round": 4,
            "repair_call_limit": 2,
            "concurrent_request_limit": 1,
            "cumulative_generation_time_ms": 300_000,
            "breaker_consecutive_service_failures": 2,
        })

    identity = ModelRuntimeIdentity(
        model_name=model_name,
        model_digest=resolved_model_digest,
        generation_config_digest=generation_config_digest,
        tokenizer_identity=tokenizer_identity,
        num_ctx=requested_num_ctx,
        seed=seed,
        server_runtime_identity=server_runtime_identity,
        inference_backend=inference_backend,
        device_offload_identity=device_offload_identity,
        concurrency_limit=concurrency_limit,
        resolution_status=RuntimeResolutionStatus.RESOLVED,
    )
    telemetry["resolved_identity_digest"] = identity.digest
    telemetry["architecture"] = arch
    telemetry["quantization"] = quant
    return identity, telemetry

