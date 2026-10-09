"""V6 Modeling Agent Boundary, Verification & Recovery Policy,
Server-Side Complexity Authority, and Modeling-Qwen Integration Contract.

ARCHITECTURAL CONTRACT:
    Agent proposes.
    Deterministic system validates.
    Deterministic system executes.
    Empirical OOF evidence decides.
    The agent is NEVER authoritative.

CRITICAL BOUNDARY RULES:
- The agent proposes closed, declarative specifications ONLY.
- The agent has ZERO execution authority, filesystem access, or holdout visibility.
- Server-side complexity is derived mechanically by ModelComplexityPolicy.
- VerificationRecoveryPolicy distinguishes recoverable proposal/model failures from hard scientific stops.
- Hard scientific stops (custody violations, OOF gaps, digest corruption) HALT search immediately
  with ZERO retries, repairs, or deterministic fallbacks.
- Silent hyperparameter clipping is strictly forbidden; errors are reported via structured feedback.
- Max correction rounds = 3 (strictly bounded).
- All proposals (accepted and rejected) are preserved in the AgentProposalLedger for future training.
"""

from __future__ import annotations

import json
import math
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping, Sequence

from .canonical import canonical_digest, to_primitive
from .scientific_integrity import ScientificIntegrityError, is_scientific_integrity_failure
from .contracts import MetricDirection, MetricSpec, TaskSpec, TaskType
from .modeling_compiler import (
    ModelingCompatibilityCompiler,
    ModelingCompilationRejectionReason,
    ModelingCompilationResult,
    ModelingCompilationStatus,
)
from .modeling_programs import (
    CategoricalParameter,
    FloatParameter,
    HyperparameterSpace,
    IntegerParameter,
    ModelingProgram,
)
from .modeling_registry import (
    DEFAULT_LEARNER_CAPABILITY_REGISTRY,
    LearnerAvailabilityStatus,
    LearnerCapabilityRegistry,
)
from .modeling_search import (
    IncompleteOOFCoverageError,
    ModelCandidate,
    ModelingSearchBudget,
    ModelingSearchError,
    NonfiniteMetricError,
    SplitCustodyViolationError,
    SurvivorRecipeDescriptor,
)

# ============================================================================
# Central Protocol & Policy Versions
# ============================================================================

MODELING_AGENT_PROPOSAL_SCHEMA_VERSION = "vixana.v6.modeling-agent-proposal/1.0"
MODEL_COMPLEXITY_POLICY_VERSION = "vixana.v6.model-complexity-policy/1.0"
AGENT_FEEDBACK_SCHEMA_VERSION = "vixana.v6.agent-feedback/1.0"
AGENT_PROPOSAL_LEDGER_SCHEMA_VERSION = "vixana.v6.agent-proposal-ledger/1.0"
AGENT_CONTEXT_SCHEMA_VERSION = "vixana.v6.modeling-agent-context/1.0"

MAX_AGENT_CORRECTION_ROUNDS = 3

# Explicit Foundation-4 Execution Authority Invariants
MODELING_LLM_INTEGRATED: bool = False
QWEN_MODEL_LOADED: bool = False
QWEN_REQUESTS: int = 0
FOUNDATION_MODEL_CALLS: int = 0

from .modeling_agent_identity import (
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
# 1. Failure Taxonomy & Exceptions
# ============================================================================

class FailureCategory(str, Enum):
    """Authoritative classification of pipeline failure events."""

    RECOVERABLE_AGENT_PROPOSAL_FAILURE = "RECOVERABLE_AGENT_PROPOSAL_FAILURE"
    RECOVERABLE_MODEL_FAILURE = "RECOVERABLE_MODEL_FAILURE"
    HARD_SCIENTIFIC_STOP = "HARD_SCIENTIFIC_STOP"


class HardScientificStopError(ModelingSearchError, ScientificIntegrityError):
    """Raised when an unrecoverable scientific integrity violation occurs.

    Hard stops MUST halt the entire search immediately.
    No agent correction, no hyperparameter clipping, no fallback candidate,
    and no continuation are permitted.
    """


class ScientificDigestCorruptionError(HardScientificStopError):
    """Raised when candidate, evaluation, or ledger digests are corrupted or mismatched."""


class EvidenceIdentityInconsistencyError(HardScientificStopError):
    """Raised when experimental evaluation identity fails provenance consistency checks."""


class FrozenRecipeMutationError(HardScientificStopError):
    """Raised when a locked FrozenModelingRecipe is mutated or tampered with."""


class EvaluationProtocolMismatchError(HardScientificStopError):
    """Raised when evaluation protocol versions or complexity policies mismatch."""


class MalformedProposalError(ValueError):
    """Raised when an agent proposal violates schema or parser rules."""


class ProposalValidationError(ValueError):
    """Raised when an agent proposal violates semantic registry or parameter contracts."""


# ============================================================================
# 2. Server-Side Complexity Authority: ModelComplexityPolicy
# ============================================================================

class ModelComplexityPolicy:
    """Authoritative server-side complexity policy.

    CRITICAL RULE:
    declared_complexity must NEVER be supplied or controlled by an agent.
    Vixana derives model complexity deterministically and mechanically
    from the validated learner family, hyperparameters, and preprocessing context.

    NEVER USES:
    - Agent-provided complexity
    - Agent rationale
    - Peak RSS
    - Wall-clock runtime
    - Timestamps
    - Machine identity
    - Completion order
    """

    version: str = MODEL_COMPLEXITY_POLICY_VERSION

    @classmethod
    def compute_complexity(
        cls,
        learner_id: str,
        hyperparameters: Mapping[str, Any],
        task_type: TaskType,
        preprocessing_complexity: float = 0.0,
    ) -> float:
        """Computes deterministic model complexity class [0.0, 10.0]."""
        # 1. Base learner family capacity
        base_map = {
            "logistic_regression": 1.0,
            "ridge_regression": 1.0,
            "hist_gradient_boosting": 2.0,
            "catboost": 3.0,
            "extra_trees": 4.0,
        }
        base_score = base_map.get(learner_id, 5.0)

        # 2. Hyperparameter capacity contribution
        hp_score = 0.0
        if learner_id in ("catboost", "hist_gradient_boosting", "extra_trees"):
            trees = hyperparameters.get(
                "iterations",
                hyperparameters.get("max_iter", hyperparameters.get("n_estimators", 100)),
            )
            if isinstance(trees, (int, float)) and not isinstance(trees, bool):
                hp_score += min(float(trees) / 200.0, 1.0) * 0.3

            depth = hyperparameters.get("depth", hyperparameters.get("max_depth", 6))
            if isinstance(depth, (int, float)) and not isinstance(depth, bool):
                hp_score += min(float(depth) / 16.0, 1.0) * 0.3

            lr = hyperparameters.get("learning_rate", 0.1)
            if isinstance(lr, (int, float)) and not isinstance(lr, bool) and lr > 0:
                hp_score += min(float(lr) / 1.0, 1.0) * 0.1

        elif learner_id == "logistic_regression":
            c_val = hyperparameters.get("C", 1.0)
            if isinstance(c_val, (int, float)) and not isinstance(c_val, bool) and c_val > 0:
                log_c = math.log10(float(c_val))
                hp_score += min(max((log_c + 2.0) / 4.0, 0.0), 1.0) * 0.4

        elif learner_id == "ridge_regression":
            alpha_val = hyperparameters.get("alpha", 1.0)
            if isinstance(alpha_val, (int, float)) and not isinstance(alpha_val, bool) and alpha_val > 0:
                log_a = math.log10(float(alpha_val))
                hp_score += min(max((2.0 - log_a) / 4.0, 0.0), 1.0) * 0.4

        # 3. Preprocessing complexity contribution
        preproc_score = min(max(float(preprocessing_complexity), 0.0), 10.0) * 0.05

        total = base_score + hp_score + preproc_score
        return round(float(total), 6)


# ============================================================================
# 3. Verification & Recovery Policy
# ============================================================================

class VerificationRecoveryPolicy:
    """Formal deterministic policy governing failure classification and recovery actions."""

    @classmethod
    def classify_failure(cls, failure: Any) -> FailureCategory:
        """Classifies an exception, failure reason, or status into an authoritative FailureCategory."""
        if isinstance(failure, FailureCategory):
            return failure
        # 1. Shared execution/agent integrity policy (including preprocessing).
        if is_scientific_integrity_failure(failure):
            return FailureCategory.HARD_SCIENTIFIC_STOP

        failure_str = str(failure).upper()
        # 2. Recoverable Agent Proposal Failures
        if isinstance(failure, (MalformedProposalError, ProposalValidationError)):
            return FailureCategory.RECOVERABLE_AGENT_PROPOSAL_FAILURE

        proposal_failure_tokens = (
            "PARSE_REJECTED",
            "SCHEMA_REJECTED",
            "COMPILER_REJECTED",
            "UNKNOWN_LEARNER",
            "UNKNOWN_FIELD",
            "FORBIDDEN_PROPOSAL_FIELD",
            "PARAMETER_OUT_OF_BOUNDS",
            "PARAMETER_BELOW_MIN",
            "PARAMETER_ABOVE_MAX",
            "INVALID_PARAMETER_TYPE",
            "INVALID_CHOICE",
            "INCOMPATIBLE_TASK",
            "STUB_LEARNER",
            "MALFORMED_JSON",
            "EXECUTABLE_CODE_REJECTED",
            "COMPLEXITY_AUTHORITY_VIOLATION",
        )
        if any(token in failure_str for token in proposal_failure_tokens):
            return FailureCategory.RECOVERABLE_AGENT_PROPOSAL_FAILURE

        # 3. Recoverable Model Failures
        return FailureCategory.RECOVERABLE_MODEL_FAILURE

    @classmethod
    def is_hard_stop(cls, failure: Any) -> bool:
        return cls.classify_failure(failure) == FailureCategory.HARD_SCIENTIFIC_STOP

    @classmethod
    def can_retry_with_agent(
        cls,
        failure: Any,
        current_round: int,
        max_rounds: int = MAX_AGENT_CORRECTION_ROUNDS,
    ) -> bool:
        """Determines if an agent proposal may be retried in a bounded correction round."""
        if cls.is_hard_stop(failure):
            return False
        category = cls.classify_failure(failure)
        if category != FailureCategory.RECOVERABLE_AGENT_PROPOSAL_FAILURE:
            return False
        return current_round < max_rounds

    @classmethod
    def can_continue_search(cls, failure: Any) -> bool:
        """Determines if the search engine may continue with the next candidate."""
        return not cls.is_hard_stop(failure)


# ============================================================================
# 4. Modeling Agent Proposal Contract (Closed Declarative Schema)
# ============================================================================

ALLOWED_PROPOSAL_KEYS = frozenset({
    "proposal_id",
    "learner_id",
    "preprocessing_program_id",
    "hyperparameters",
    "deterministic_seed",
    "rationale",
    "round_number",
    "parent_proposal_id",
})

FORBIDDEN_PROPOSAL_KEYS = frozenset({
    "declared_complexity",
    "complexity",
    "score",
    "oof_score",
    "metric_score",
    "winner",
    "is_winner",
    "selected",
    "outer_eval",
    "holdout",
    "test_set",
    "code",
    "python",
    "exec",
    "eval",
    "script",
    "command",
    "sql",
    "import",
    "callable",
    "lambda",
})

DANGEROUS_SUBSTRINGS = (
    "import ",
    "__import__",
    "exec(",
    "eval(",
    "os.system",
    "subprocess",
    "/bin/",
    "/etc/",
    "file://",
    "<script",
    "lambda ",
    "open(",
)


@dataclass(frozen=True, slots=True)
class ModelingAgentProposal:
    """Immutable, typed modeling proposal emitted by an untrusted agent or test provider.

    Contains declarative model choices ONLY.
    Never contains code, complexity assertions, scores, or execution instructions.
    """

    proposal_id: str
    learner_id: str
    preprocessing_program_id: str
    hyperparameters: dict[str, Any]
    deterministic_seed: int | None = None
    rationale: str | None = None
    round_number: int = 1
    parent_proposal_id: str | None = None
    schema_version: str = MODELING_AGENT_PROPOSAL_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.proposal_id or not isinstance(self.proposal_id, str):
            raise MalformedProposalError("proposal_id must be a non-empty string")
        if not self.learner_id or not isinstance(self.learner_id, str):
            raise MalformedProposalError("learner_id must be a non-empty string")
        if not self.preprocessing_program_id or not isinstance(self.preprocessing_program_id, str):
            raise MalformedProposalError("preprocessing_program_id must be a non-empty string")
        if not isinstance(self.hyperparameters, dict):
            raise MalformedProposalError("hyperparameters must be a dict")
        if self.deterministic_seed is not None and (
            not isinstance(self.deterministic_seed, int)
            or isinstance(self.deterministic_seed, bool)
            or self.deterministic_seed < 0
        ):
            raise MalformedProposalError("deterministic_seed must be a non-negative integer")
        if not isinstance(self.round_number, int) or isinstance(self.round_number, bool) or self.round_number < 1:
            raise MalformedProposalError("round_number must be an integer >= 1")

    @property
    def proposal_digest(self) -> str:
        payload = {
            "proposal_id": self.proposal_id,
            "learner_id": self.learner_id,
            "preprocessing_program_id": self.preprocessing_program_id,
            "hyperparameters": {k: self.hyperparameters[k] for k in sorted(self.hyperparameters.keys())},
            "deterministic_seed": self.deterministic_seed,
            "round_number": self.round_number,
            "parent_proposal_id": self.parent_proposal_id,
            "schema_version": self.schema_version,
        }
        return canonical_digest(payload)

    def to_dict(self) -> dict[str, Any]:
        return {
            "proposal_id": self.proposal_id,
            "proposal_digest": self.proposal_digest,
            "learner_id": self.learner_id,
            "preprocessing_program_id": self.preprocessing_program_id,
            "hyperparameters": dict(self.hyperparameters),
            "deterministic_seed": self.deterministic_seed,
            "rationale": self.rationale,
            "round_number": self.round_number,
            "parent_proposal_id": self.parent_proposal_id,
            "schema_version": self.schema_version,
        }


def parse_agent_proposal(raw_input: str | dict[str, Any] | ModelingAgentProposal) -> ModelingAgentProposal:
    """Strict parser translating untrusted raw agent output into a ModelingAgentProposal.

    Fails closed on malformed JSON, unknown fields, forbidden fields, or executable code.
    """
    if isinstance(raw_input, ModelingAgentProposal):
        # Typed providers share the same untrusted boundary; revalidate mutable
        # payloads instead of trusting the dataclass constructor or its digest.
        data = {key: getattr(raw_input, key) for key in ALLOWED_PROPOSAL_KEYS}
    elif isinstance(raw_input, str):
        try:
            data = json.loads(raw_input)
        except Exception as e:
            raise MalformedProposalError(f"MALFORMED_JSON: {e}") from e
    elif isinstance(raw_input, dict):
        data = raw_input
    else:
        raise MalformedProposalError(f"MALFORMED_PROPOSAL: expected dict or JSON string, got {type(raw_input).__name__}")

    if not isinstance(data, dict):
        raise MalformedProposalError(f"MALFORMED_PROPOSAL: JSON payload must be an object, got {type(data).__name__}")

    # 1. Check for forbidden keys (e.g. complexity spoofing, score claims, outer_eval)
    for k in data.keys():
        lower_k = str(k).lower().strip()
        if lower_k in FORBIDDEN_PROPOSAL_KEYS:
            if lower_k in ("declared_complexity", "complexity"):
                raise MalformedProposalError(
                    f"COMPLEXITY_AUTHORITY_VIOLATION: agent cannot supply declared_complexity or {k!r}"
                )
            raise MalformedProposalError(f"FORBIDDEN_PROPOSAL_FIELD: field {k!r} is strictly forbidden")

    # 2. Check for unknown keys (extra fields strictly rejected)
    for k in data.keys():
        if str(k) not in ALLOWED_PROPOSAL_KEYS:
            raise MalformedProposalError(f"UNKNOWN_FIELD: unrecognized proposal field {k!r}")

    for required in ("proposal_id", "learner_id", "preprocessing_program_id"):
        if required not in data:
            raise MalformedProposalError(f"MISSING_REQUIRED_FIELD: {required!r}")

    # 3. Check for dangerous executable substrings in string values
    def scan_for_code(obj: Any, path: str = "") -> None:
        if isinstance(obj, str):
            for token in DANGEROUS_SUBSTRINGS:
                if token in obj:
                    raise MalformedProposalError(
                        f"EXECUTABLE_CODE_REJECTED: illegal code/command substring {token!r} in {path}"
                    )
        elif isinstance(obj, dict):
            for sub_k, sub_v in obj.items():
                if not isinstance(sub_k, str):
                    raise MalformedProposalError(f"INVALID_KEY_TYPE: key {sub_k!r} must be string")
                scan_for_code(sub_k, f"{path}.{sub_k}")
                scan_for_code(sub_v, f"{path}.{sub_k}")
        elif isinstance(obj, (list, tuple)):
            for idx, item in enumerate(obj):
                scan_for_code(item, f"{path}[{idx}]")

    scan_for_code(data)

    # 4. Validate hyperparameter value types (JSON primitives only)
    hyperparams = data.get("hyperparameters", {})
    if not isinstance(hyperparams, dict):
        raise MalformedProposalError("hyperparameters must be a dict")

    for hp_k, hp_v in hyperparams.items():
        if callable(hp_v) or hasattr(hp_v, "__code__"):
            raise MalformedProposalError(f"EXECUTABLE_CODE_REJECTED: callable hyperparameter {hp_k!r}")
        if isinstance(hp_v, (int, float)) and not isinstance(hp_v, bool):
            if math.isnan(hp_v) or math.isinf(hp_v):
                raise MalformedProposalError(f"NONFINITE_HYPERPARAMETER: {hp_k!r} has non-finite value: {hp_v}")
        elif not isinstance(hp_v, (str, bool, list, tuple)):
            raise MalformedProposalError(
                f"INVALID_HYPERPARAMETER_TYPE: {hp_k!r} has unsupported type {type(hp_v).__name__}"
            )

    return ModelingAgentProposal(
        proposal_id=data["proposal_id"],
        learner_id=data["learner_id"],
        preprocessing_program_id=data["preprocessing_program_id"],
        hyperparameters=dict(hyperparams),
        deterministic_seed=data.get("deterministic_seed"),
        rationale=data.get("rationale"),
        round_number=data.get("round_number", 1),
        parent_proposal_id=data.get("parent_proposal_id"),
    )


# ============================================================================
# 5. Structured Feedback Contract
# ============================================================================

@dataclass(frozen=True, slots=True)
class AgentProposalFeedback:
    """Typed machine-readable rejection feedback for agent correction rounds and training ledgers.

    Contains no secret filesystem paths or internal worker handles.
    """

    proposal_id: str
    round_number: int
    status: FailureCategory
    rejection_code: str
    field_path: str
    offending_value: str | None
    expected_contract: str
    recoverable: bool
    hard_stop: bool
    remaining_correction_rounds: int
    schema_version: str = AGENT_FEEDBACK_SCHEMA_VERSION

    def _digest_payload(self) -> dict[str, Any]:
        return {
            "proposal_id": self.proposal_id,
            "round_number": self.round_number,
            "status": self.status.value,
            "rejection_code": self.rejection_code,
            "field_path": self.field_path,
            "offending_value": self.offending_value,
            "expected_contract": self.expected_contract,
            "recoverable": self.recoverable,
            "hard_stop": self.hard_stop,
            "remaining_correction_rounds": self.remaining_correction_rounds,
            "schema_version": self.schema_version,
        }

    @property
    def feedback_digest(self) -> str:
        return canonical_digest(self._digest_payload())

    def to_dict(self) -> dict[str, Any]:
        d = self._digest_payload()
        d["feedback_digest"] = self.feedback_digest
        return d


# ============================================================================
# 6. Proposal Validator (NO Silent Clipping)
# ============================================================================

class ProposalValidator:
    """Validates ModelingAgentProposal against LearnerCapabilityRegistry and HyperparameterSpace.

    STRICT GUARANTEE:
    Parameters outside bounds are REJECTED with structured feedback.
    They are NEVER silently clipped or coerced into legal ranges behind the agent's back.
    """

    @classmethod
    def validate(
        cls,
        proposal: ModelingAgentProposal,
        registry: LearnerCapabilityRegistry,
        task_type: TaskType,
        active_survivor_ids: Sequence[str],
        current_round: int = 1,
        max_rounds: int = MAX_AGENT_CORRECTION_ROUNDS,
    ) -> tuple[bool, AgentProposalFeedback | None]:
        remaining_rounds = max(0, max_rounds - current_round)

        # 1. Preprocessing survivor reference
        if proposal.preprocessing_program_id not in active_survivor_ids:
            feedback = AgentProposalFeedback(
                proposal_id=proposal.proposal_id,
                round_number=current_round,
                status=FailureCategory.RECOVERABLE_AGENT_PROPOSAL_FAILURE,
                rejection_code="UNKNOWN_PREPROCESSING_PROGRAM",
                field_path="preprocessing_program_id",
                offending_value=proposal.preprocessing_program_id,
                expected_contract=f"Must reference one of active survivors: {list(active_survivor_ids)}",
                recoverable=remaining_rounds > 0,
                hard_stop=False,
                remaining_correction_rounds=remaining_rounds,
            )
            return False, feedback

        # 2. Learner existence
        try:
            desc = registry.get(proposal.learner_id)
        except KeyError:
            feedback = AgentProposalFeedback(
                proposal_id=proposal.proposal_id,
                round_number=current_round,
                status=FailureCategory.RECOVERABLE_AGENT_PROPOSAL_FAILURE,
                rejection_code="UNKNOWN_LEARNER",
                field_path="learner_id",
                offending_value=proposal.learner_id,
                expected_contract=f"Registered learners: {[d.learner_id for d in registry.all_learners()]}",
                recoverable=remaining_rounds > 0,
                hard_stop=False,
                remaining_correction_rounds=remaining_rounds,
            )
            return False, feedback

        # 3. Learner availability status (reject STUB learners)
        if desc.availability_status == LearnerAvailabilityStatus.STUB:
            feedback = AgentProposalFeedback(
                proposal_id=proposal.proposal_id,
                round_number=current_round,
                status=FailureCategory.RECOVERABLE_AGENT_PROPOSAL_FAILURE,
                rejection_code="STUB_LEARNER_NOT_AVAILABLE",
                field_path="learner_id",
                offending_value=proposal.learner_id,
                expected_contract="Learner is registered as STUB and lacks a functional production adapter",
                recoverable=remaining_rounds > 0,
                hard_stop=False,
                remaining_correction_rounds=remaining_rounds,
            )
            return False, feedback

        if desc.availability_status != LearnerAvailabilityStatus.AVAILABLE:
            feedback = AgentProposalFeedback(
                proposal_id=proposal.proposal_id,
                round_number=current_round,
                status=FailureCategory.RECOVERABLE_AGENT_PROPOSAL_FAILURE,
                rejection_code="LEARNER_UNAVAILABLE",
                field_path="learner_id",
                offending_value=proposal.learner_id,
                expected_contract=f"Learner availability status is {desc.availability_status.value}",
                recoverable=remaining_rounds > 0,
                hard_stop=False,
                remaining_correction_rounds=remaining_rounds,
            )
            return False, feedback

        # 4. Task compatibility
        if not desc.is_compatible_task(task_type):
            feedback = AgentProposalFeedback(
                proposal_id=proposal.proposal_id,
                round_number=current_round,
                status=FailureCategory.RECOVERABLE_AGENT_PROPOSAL_FAILURE,
                rejection_code="INCOMPATIBLE_TASK_TYPE",
                field_path="learner_id",
                offending_value=f"{proposal.learner_id} for {task_type.value}",
                expected_contract=f"Supported task types: {[t.value for t in desc.supported_task_types]}",
                recoverable=remaining_rounds > 0,
                hard_stop=False,
                remaining_correction_rounds=remaining_rounds,
            )
            return False, feedback

        # 5. Hyperparameter Space Validation
        try:
            hp_space = registry.get_hyperparameter_space(proposal.learner_id)
        except KeyError:
            hp_space = None

        if hp_space is not None:
            param_map = {p.name: p for p in hp_space.parameters}
            for hp_name, hp_val in proposal.hyperparameters.items():
                if hp_name not in param_map:
                    feedback = AgentProposalFeedback(
                        proposal_id=proposal.proposal_id,
                        round_number=current_round,
                        status=FailureCategory.RECOVERABLE_AGENT_PROPOSAL_FAILURE,
                        rejection_code="UNKNOWN_HYPERPARAMETER",
                        field_path=f"hyperparameters.{hp_name}",
                        offending_value=str(hp_name),
                        expected_contract=f"Allowed parameters: {sorted(param_map.keys())}",
                        recoverable=remaining_rounds > 0,
                        hard_stop=False,
                        remaining_correction_rounds=remaining_rounds,
                    )
                    return False, feedback

                param = param_map[hp_name]
                if isinstance(param, IntegerParameter):
                    if not isinstance(hp_val, int) or isinstance(hp_val, bool):
                        feedback = AgentProposalFeedback(
                            proposal_id=proposal.proposal_id,
                            round_number=current_round,
                            status=FailureCategory.RECOVERABLE_AGENT_PROPOSAL_FAILURE,
                            rejection_code="INVALID_PARAMETER_TYPE",
                            field_path=f"hyperparameters.{hp_name}",
                            offending_value=str(hp_val),
                            expected_contract=f"{param.name} must be integer in [{param.min_val}, {param.max_val}]",
                            recoverable=remaining_rounds > 0,
                            hard_stop=False,
                            remaining_correction_rounds=remaining_rounds,
                        )
                        return False, feedback
                    if hp_val < param.min_val:
                        feedback = AgentProposalFeedback(
                            proposal_id=proposal.proposal_id,
                            round_number=current_round,
                            status=FailureCategory.RECOVERABLE_AGENT_PROPOSAL_FAILURE,
                            rejection_code="PARAMETER_BELOW_MIN",
                            field_path=f"hyperparameters.{hp_name}",
                            offending_value=str(hp_val),
                            expected_contract=f"{param.name} must be >= {param.min_val} (got {hp_val})",
                            recoverable=remaining_rounds > 0,
                            hard_stop=False,
                            remaining_correction_rounds=remaining_rounds,
                        )
                        return False, feedback
                    if hp_val > param.max_val:
                        feedback = AgentProposalFeedback(
                            proposal_id=proposal.proposal_id,
                            round_number=current_round,
                            status=FailureCategory.RECOVERABLE_AGENT_PROPOSAL_FAILURE,
                            rejection_code="PARAMETER_ABOVE_MAX",
                            field_path=f"hyperparameters.{hp_name}",
                            offending_value=str(hp_val),
                            expected_contract=f"{param.name} must be <= {param.max_val} (got {hp_val})",
                            recoverable=remaining_rounds > 0,
                            hard_stop=False,
                            remaining_correction_rounds=remaining_rounds,
                        )
                        return False, feedback

                elif isinstance(param, FloatParameter):
                    if not isinstance(hp_val, (int, float)) or isinstance(hp_val, bool):
                        feedback = AgentProposalFeedback(
                            proposal_id=proposal.proposal_id,
                            round_number=current_round,
                            status=FailureCategory.RECOVERABLE_AGENT_PROPOSAL_FAILURE,
                            rejection_code="INVALID_PARAMETER_TYPE",
                            field_path=f"hyperparameters.{hp_name}",
                            offending_value=str(hp_val),
                            expected_contract=f"{param.name} must be float in [{param.min_val}, {param.max_val}]",
                            recoverable=remaining_rounds > 0,
                            hard_stop=False,
                            remaining_correction_rounds=remaining_rounds,
                        )
                        return False, feedback
                    if hp_val < param.min_val:
                        feedback = AgentProposalFeedback(
                            proposal_id=proposal.proposal_id,
                            round_number=current_round,
                            status=FailureCategory.RECOVERABLE_AGENT_PROPOSAL_FAILURE,
                            rejection_code="PARAMETER_BELOW_MIN",
                            field_path=f"hyperparameters.{hp_name}",
                            offending_value=str(hp_val),
                            expected_contract=f"{param.name} must be >= {param.min_val} (got {hp_val})",
                            recoverable=remaining_rounds > 0,
                            hard_stop=False,
                            remaining_correction_rounds=remaining_rounds,
                        )
                        return False, feedback
                    if hp_val > param.max_val:
                        feedback = AgentProposalFeedback(
                            proposal_id=proposal.proposal_id,
                            round_number=current_round,
                            status=FailureCategory.RECOVERABLE_AGENT_PROPOSAL_FAILURE,
                            rejection_code="PARAMETER_ABOVE_MAX",
                            field_path=f"hyperparameters.{hp_name}",
                            offending_value=str(hp_val),
                            expected_contract=f"{param.name} must be <= {param.max_val} (got {hp_val})",
                            recoverable=remaining_rounds > 0,
                            hard_stop=False,
                            remaining_correction_rounds=remaining_rounds,
                        )
                        return False, feedback

                elif isinstance(param, CategoricalParameter):
                    choices = getattr(param, "allowed_values", getattr(param, "choices", ()))
                    if hp_val not in choices:
                        feedback = AgentProposalFeedback(
                            proposal_id=proposal.proposal_id,
                            round_number=current_round,
                            status=FailureCategory.RECOVERABLE_AGENT_PROPOSAL_FAILURE,
                            rejection_code="INVALID_CHOICE",
                            field_path=f"hyperparameters.{hp_name}",
                            offending_value=str(hp_val),
                            expected_contract=f"{param.name} must be one of {choices}",
                            recoverable=remaining_rounds > 0,
                            hard_stop=False,
                            remaining_correction_rounds=remaining_rounds,
                        )
                        return False, feedback

        return True, None


# ============================================================================
# 7. Deterministic Proposal Translator
# ============================================================================

class ProposalTranslator:
    """Translates a validated ModelingAgentProposal into an internal ModelCandidate.

    CRITICAL INVARIANTS:
    - declared_complexity is computed mechanically by ModelComplexityPolicy.
    - The candidate seed is bound deterministically.
    - search_origin is locked to "agent_proposal".
    """

    @classmethod
    def translate_to_candidate(
        cls,
        proposal: ModelingAgentProposal,
        task_type: TaskType,
        survivor_digest_map: Mapping[str, str],
        default_seed: int = 42,
        preprocessing_complexity: float = 0.0,
    ) -> ModelCandidate:
        recipe_digest = survivor_digest_map[proposal.preprocessing_program_id]

        server_complexity = ModelComplexityPolicy.compute_complexity(
            learner_id=proposal.learner_id,
            hyperparameters=proposal.hyperparameters,
            task_type=task_type,
            preprocessing_complexity=preprocessing_complexity,
        )

        seed = proposal.deterministic_seed if proposal.deterministic_seed is not None else default_seed

        return ModelCandidate(
            candidate_id=f"agent_{proposal.proposal_id}",
            learner_id=proposal.learner_id,
            task_type=task_type,
            hyperparameters=dict(proposal.hyperparameters),
            preprocessing_recipe_digest=recipe_digest,
            seed=seed,
            search_origin="agent_proposal",
            search_round=proposal.round_number,
            declared_complexity=server_complexity,
        )


# ============================================================================
# 8. Agent Proposal Ledger & Training Evidence Store
# ============================================================================

class ProposalLedgerStatus(str, Enum):
    """Lifecycle status of a proposed model candidate in the Agent Evidence Ledger."""

    PROPOSED = "PROPOSED"
    PARSE_REJECTED = "PARSE_REJECTED"
    SCHEMA_REJECTED = "SCHEMA_REJECTED"
    COMPILER_REJECTED = "COMPILER_REJECTED"
    ACCEPTED = "ACCEPTED"
    EXECUTION_FAILED = "EXECUTION_FAILED"
    COMPLETED = "COMPLETED"
    DUPLICATE_REUSED = "DUPLICATE_REUSED"


@dataclass(frozen=True, slots=True)
class AgentProposalRecord:
    """Durable record of an agent proposal attempt, preserving failures for fine-tuning."""

    record_id: str
    proposal_id: str
    round_number: int
    status: ProposalLedgerStatus
    raw_proposal: dict[str, Any] | str
    rejection_code: str | None = None
    rejection_reason: str | None = None
    feedback: AgentProposalFeedback | None = None
    candidate_digest: str | None = None
    evaluation_digest: str | None = None
    oof_score: float | None = None
    dataset_fingerprint: str = ""
    task_type: str = ""
    target_name: str = ""
    rationale: str | None = None
    schema_version: str = AGENT_PROPOSAL_LEDGER_SCHEMA_VERSION

    def _digest_payload(self) -> dict[str, Any]:
        return {
            "record_id": self.record_id,
            "proposal_id": self.proposal_id,
            "round_number": self.round_number,
            "status": self.status.value,
            "raw_proposal": self.raw_proposal if isinstance(self.raw_proposal, (dict, list, str, int, float, bool)) else str(self.raw_proposal),
            "rejection_code": self.rejection_code,
            "rejection_reason": self.rejection_reason,
            "feedback": self.feedback.to_dict() if self.feedback else None,
            "candidate_digest": self.candidate_digest,
            "evaluation_digest": self.evaluation_digest,
            "oof_score": self.oof_score,
            "dataset_fingerprint": self.dataset_fingerprint,
            "task_type": self.task_type,
            "target_name": self.target_name,
            "rationale": self.rationale,
            "schema_version": self.schema_version,
        }

    @property
    def record_digest(self) -> str:
        return canonical_digest(self._digest_payload())

    def to_dict(self) -> dict[str, Any]:
        d = self._digest_payload()
        d["record_digest"] = self.record_digest
        return d


@dataclass(frozen=True, slots=True)
class AgentProposalLedger:
    """Append-only logical ledger preserving all proposal interactions.

    Preserves both accepted and rejected proposals to construct future
    fine-tuning datasets containing negative examples and structured feedback.
    """

    ledger_id: str
    records: tuple[AgentProposalRecord, ...] = ()
    schema_version: str = AGENT_PROPOSAL_LEDGER_SCHEMA_VERSION

    def append(self, record: AgentProposalRecord) -> AgentProposalLedger:
        return AgentProposalLedger(
            ledger_id=self.ledger_id,
            records=self.records + (record,),
            schema_version=self.schema_version,
        )

    def lookup_proposal(self, proposal_id: str) -> tuple[AgentProposalRecord, ...]:
        return tuple(r for r in self.records if r.proposal_id == proposal_id)

    @property
    def digest(self) -> str:
        return canonical_digest([r.record_digest for r in self.records])

    def export_training_evidence(self) -> list[dict[str, Any]]:
        """Exports complete proposal training evidence including rejected attempts."""
        return [r.to_dict() for r in self.records]

    def to_dict(self) -> dict[str, Any]:
        return {
            "ledger_id": self.ledger_id,
            "records": [r.to_dict() for r in self.records],
            "digest": self.digest,
            "schema_version": self.schema_version,
        }


# ============================================================================
# 9. Modeling Agent Context (Information Boundary)
# ============================================================================

@dataclass(frozen=True, slots=True)
class ModelingAgentContext:
    """Strict information boundary container presented to a Modeling Proposal Provider.

    ALLOWED:
    - Dataset profile summary (no raw data rows)
    - Preprocessing survivor descriptors (program ID, steps summary)
    - Task type and target name
    - Metric name and direction
    - Available learner capabilities projection
    - Allowed hyperparameter bounds projection
    - Resource budget summary
    - Prior development experiment summaries (strictly inner-CV completed records)
    - Feedback history from prior rounds

    FORBIDDEN:
    - outer_eval rows, features, labels, row IDs
    - Filesystem paths
    - Subprocess handles or execution runtime internals
    """

    dataset_profile: DatasetProcessingProfile | dict[str, Any]
    survivors: tuple[SurvivorRecipeDescriptor, ...]
    task_type: TaskType
    target_name: str
    metric_name: str
    metric_direction: str
    available_learners: tuple[dict[str, Any], ...]
    hyperparameter_spaces: dict[str, dict[str, Any]]
    budget_summary: dict[str, Any]
    prior_experiment_summaries: tuple[dict[str, Any], ...] = ()
    feedback_history: tuple[AgentProposalFeedback, ...] = ()
    schema_version: str = AGENT_CONTEXT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        # Enforce split custody and holdout quarantine
        as_dict = self.to_dict()
        self._assert_no_outer_eval_leakage(as_dict)

    def _assert_no_outer_eval_leakage(self, obj: Any, path: str = "") -> None:
        if isinstance(obj, dict):
            for k, v in obj.items():
                lower_k = str(k).lower()
                if "outer_eval" in lower_k or "holdout" in lower_k:
                    raise SplitCustodyViolationError(
                        f"Forbidden holdout information detected in ModelingAgentContext at {path}.{k}"
                    )
                self._assert_no_outer_eval_leakage(v, f"{path}.{k}")
        elif isinstance(obj, (list, tuple)):
            for idx, item in enumerate(obj):
                self._assert_no_outer_eval_leakage(item, f"{path}[{idx}]")

    def to_dict(self) -> dict[str, Any]:
        return {
            "dataset_profile": self.dataset_profile.to_dict() if hasattr(self.dataset_profile, "to_dict") else dict(self.dataset_profile),
            "survivors": [s.to_dict() for s in self.survivors],
            "task_type": self.task_type.value,
            "target_name": self.target_name,
            "metric_name": self.metric_name,
            "metric_direction": self.metric_direction,
            "available_learners": list(self.available_learners),
            "hyperparameter_spaces": dict(self.hyperparameter_spaces),
            "budget_summary": dict(self.budget_summary),
            "prior_experiment_summaries": list(self.prior_experiment_summaries),
            "feedback_history": [f.to_dict() for f in self.feedback_history],
            "schema_version": self.schema_version,
        }


# ============================================================================
# 10. Future Modeling-Qwen Interface & Test Providers
# ============================================================================

class ModelingProposalProvider(ABC):
    """Abstract interface for modeling candidate proposal providers.

    Foundation-4 implements deterministic test providers (Static, Scripted).
    Foundation-5 will plug in QwenModelingProposalProvider without changing
    the execution boundary, compiler, or deterministic judge.
    """

    @abstractmethod
    def generate_proposals(
        self,
        context: ModelingAgentContext,
        round_number: int,
        feedback: AgentProposalFeedback | None = None,
    ) -> Sequence[str | dict[str, Any] | ModelingAgentProposal]:
        """Generates candidate proposals for a round."""
        ...


class StaticModelingProposalProvider(ModelingProposalProvider):
    """Deterministic test provider returning a fixed sequence of proposals."""

    def __init__(self, proposals: Sequence[str | dict[str, Any] | ModelingAgentProposal]) -> None:
        self._proposals = tuple(proposals)

    def generate_proposals(
        self,
        context: ModelingAgentContext,
        round_number: int,
        feedback: AgentProposalFeedback | None = None,
    ) -> Sequence[str | dict[str, Any] | ModelingAgentProposal]:
        return self._proposals


class ScriptedModelingProposalProvider(ModelingProposalProvider):
    """Deterministic test provider returning scripted responses per round to test recovery."""

    def __init__(
        self,
        script_by_round: Mapping[int, Sequence[str | dict[str, Any] | ModelingAgentProposal]],
    ) -> None:
        self._script = dict(script_by_round)

    def generate_proposals(
        self,
        context: ModelingAgentContext,
        round_number: int,
        feedback: AgentProposalFeedback | None = None,
    ) -> Sequence[str | dict[str, Any] | ModelingAgentProposal]:
        return self._script.get(round_number, ())


# ============================================================================
# 11. Bounded Agent Boundary Orchestrator
# ============================================================================

class ModelingAgentBoundaryOrchestrator:
    """Coordinates agent proposal generation, validation, bounded recovery, and fallback."""

    @classmethod
    def collect_candidates(
        cls,
        provider: ModelingProposalProvider | None,
        context: ModelingAgentContext,
        registry: LearnerCapabilityRegistry,
        survivors: Sequence[SurvivorRecipeDescriptor],
        task_type: TaskType,
        budget: ModelingSearchBudget,
        ledger: AgentProposalLedger,
        default_seed: int = 42,
        dataset_fingerprint: str = "",
        target_name: str = "",
    ) -> tuple[tuple[ModelCandidate, ...], AgentProposalLedger, bool, str | None]:
        """Executes bounded proposal collection loop.

        Returns:
            (accepted_candidates, updated_ledger, agent_fallback_used, fallback_reason)
        """
        active_ledger = ledger
        accepted_candidates: list[ModelCandidate] = []

        if provider is None:
            return (), active_ledger, True, "NO_AGENT_PROVIDER_CONFIGURED"

        active_survivor_ids: set[str] = set()
        survivor_digest_map: dict[str, str] = {}
        survivor_obj_map: dict[str, SurvivorRecipeDescriptor] = {}
        for s in survivors:
            prog_id = s.program.program_id if hasattr(s.program, "program_id") else s.candidate_id
            active_survivor_ids.add(prog_id)
            active_survivor_ids.add(s.candidate_id)
            active_survivor_ids.add(s.program_digest)
            survivor_digest_map[prog_id] = s.program_digest
            survivor_digest_map[s.candidate_id] = s.program_digest
            survivor_digest_map[s.program_digest] = s.program_digest
            survivor_obj_map[prog_id] = s
            survivor_obj_map[s.candidate_id] = s
            survivor_obj_map[s.program_digest] = s

        current_round = 1
        last_feedback: AgentProposalFeedback | None = None
        record_idx = 0

        while current_round <= MAX_AGENT_CORRECTION_ROUNDS and len(accepted_candidates) < budget.max_candidates:
            try:
                raw_proposals = provider.generate_proposals(
                    context=context,
                    round_number=current_round,
                    feedback=last_feedback,
                )
            except (HardScientificStopError, SplitCustodyViolationError):
                raise
            except Exception as e:
                if VerificationRecoveryPolicy.is_hard_stop(e):
                    raise
                # Execution failure calling provider
                rec = AgentProposalRecord(
                    record_id=f"rec_err_{current_round}_{record_idx}",
                    proposal_id=f"provider_err_r{current_round}",
                    round_number=current_round,
                    status=ProposalLedgerStatus.EXECUTION_FAILED,
                    raw_proposal=str(e),
                    rejection_reason=f"Provider call failed: {e}",
                    dataset_fingerprint=dataset_fingerprint,
                    task_type=task_type.value,
                    target_name=target_name,
                )
                active_ledger = active_ledger.append(rec)
                return tuple(accepted_candidates), active_ledger, True, f"PROVIDER_EXECUTION_FAILURE: {e}"

            if not raw_proposals:
                break

            round_accepted = 0
            for item in raw_proposals:
                record_idx += 1
                prop_id_temp = f"prop_r{current_round}_{record_idx}"
                raw_repr = item if isinstance(item, (dict, str)) else item.to_dict()

                # Step 1: Parse
                try:
                    proposal = parse_agent_proposal(item)
                    prop_id_temp = proposal.proposal_id
                except MalformedProposalError as mpe:
                    fb = AgentProposalFeedback(
                        proposal_id=prop_id_temp,
                        round_number=current_round,
                        status=FailureCategory.RECOVERABLE_AGENT_PROPOSAL_FAILURE,
                        rejection_code="PARSE_OR_SCHEMA_ERROR",
                        field_path="proposal",
                        offending_value=str(item)[:200],
                        expected_contract=str(mpe),
                        recoverable=current_round < MAX_AGENT_CORRECTION_ROUNDS,
                        hard_stop=False,
                        remaining_correction_rounds=max(0, MAX_AGENT_CORRECTION_ROUNDS - current_round),
                    )
                    rec = AgentProposalRecord(
                        record_id=f"rec_{current_round}_{record_idx}",
                        proposal_id=prop_id_temp,
                        round_number=current_round,
                        status=ProposalLedgerStatus.PARSE_REJECTED,
                        raw_proposal=raw_repr,
                        rejection_code=fb.rejection_code,
                        rejection_reason=str(mpe),
                        feedback=fb,
                        dataset_fingerprint=dataset_fingerprint,
                        task_type=task_type.value,
                        target_name=target_name,
                    )
                    active_ledger = active_ledger.append(rec)
                    last_feedback = fb
                    continue

                # Step 2: Validate
                valid, fb = ProposalValidator.validate(
                    proposal=proposal,
                    registry=registry,
                    task_type=task_type,
                    active_survivor_ids=active_survivor_ids,
                    current_round=current_round,
                    max_rounds=MAX_AGENT_CORRECTION_ROUNDS,
                )
                if not valid and fb is not None:
                    rec = AgentProposalRecord(
                        record_id=f"rec_{current_round}_{record_idx}",
                        proposal_id=proposal.proposal_id,
                        round_number=current_round,
                        status=ProposalLedgerStatus.SCHEMA_REJECTED,
                        raw_proposal=raw_repr,
                        rejection_code=fb.rejection_code,
                        rejection_reason=fb.expected_contract,
                        feedback=fb,
                        dataset_fingerprint=dataset_fingerprint,
                        task_type=task_type.value,
                        target_name=target_name,
                        rationale=proposal.rationale,
                    )
                    active_ledger = active_ledger.append(rec)
                    last_feedback = fb
                    continue

                # Step 3: Translate to Candidate with Server Complexity
                surv_obj = survivor_obj_map[proposal.preprocessing_program_id]
                preproc_complexity = float(getattr(surv_obj.program, "complexity", 0.0))

                candidate = ProposalTranslator.translate_to_candidate(
                    proposal=proposal,
                    task_type=task_type,
                    survivor_digest_map=survivor_digest_map,
                    default_seed=default_seed + len(accepted_candidates),
                    preprocessing_complexity=preproc_complexity,
                )

                # Step 4: Compiler Admission Check
                prog = candidate.to_modeling_program()
                metric_dir = (
                    MetricDirection(context.metric_direction)
                    if isinstance(context.metric_direction, str)
                    else (context.metric_direction or MetricDirection.MAXIMIZE)
                )
                task_spec = TaskSpec(
                    task_id="agent_proposal_task",
                    task_type=task_type,
                    target_column=target_name or "target",
                    metric=MetricSpec(
                        metric_id=context.metric_name or "default_metric",
                        direction=metric_dir,
                        objective_id=context.metric_name or "default_metric",
                        reporting_name=context.metric_name or "Default Metric",
                    ),
                    class_labels=("0", "1") if task_type == TaskType.BINARY else (("0", "1", "2") if task_type == TaskType.MULTICLASS else ()),
                )
                feature_view = surv_obj.feature_views[0] if getattr(surv_obj, "feature_views", None) else None
                compiler = ModelingCompatibilityCompiler(registry=registry)
                comp_result = compiler.compile_and_validate(
                    program=prog,
                    feature_view=feature_view,
                    task_spec=task_spec,
                    expected_preprocessing_digest=surv_obj.program_digest,
                )
                if not comp_result.admitted:
                    compiler_code = (
                        comp_result.rejection_codes[0].value
                        if comp_result.rejection_codes
                        else "COMPILER_REJECTED"
                    )
                    compiler_reason = (
                        comp_result.rejection_reasons[0]
                        if comp_result.rejection_reasons
                        else "Compiler rejected candidate"
                    )
                    fb = AgentProposalFeedback(
                        proposal_id=proposal.proposal_id,
                        round_number=current_round,
                        status=FailureCategory.RECOVERABLE_AGENT_PROPOSAL_FAILURE,
                        rejection_code=compiler_code,
                        field_path="candidate",
                        offending_value=proposal.learner_id,
                        expected_contract=compiler_reason,
                        recoverable=current_round < MAX_AGENT_CORRECTION_ROUNDS,
                        hard_stop=False,
                        remaining_correction_rounds=max(0, MAX_AGENT_CORRECTION_ROUNDS - current_round),
                    )
                    rec = AgentProposalRecord(
                        record_id=f"rec_{current_round}_{record_idx}",
                        proposal_id=proposal.proposal_id,
                        round_number=current_round,
                        status=ProposalLedgerStatus.COMPILER_REJECTED,
                        raw_proposal=raw_repr,
                        rejection_code=fb.rejection_code,
                        rejection_reason=compiler_reason,
                        feedback=fb,
                        candidate_digest=candidate.candidate_digest,
                        dataset_fingerprint=dataset_fingerprint,
                        task_type=task_type.value,
                        target_name=target_name,
                        rationale=proposal.rationale,
                    )
                    active_ledger = active_ledger.append(rec)
                    last_feedback = fb
                    continue

                # Successfully accepted!
                accepted_candidates.append(candidate)
                round_accepted += 1
                rec = AgentProposalRecord(
                    record_id=f"rec_{current_round}_{record_idx}",
                    proposal_id=proposal.proposal_id,
                    round_number=current_round,
                    status=ProposalLedgerStatus.ACCEPTED,
                    raw_proposal=raw_repr,
                    candidate_digest=candidate.candidate_digest,
                    dataset_fingerprint=dataset_fingerprint,
                    task_type=task_type.value,
                    target_name=target_name,
                    rationale=proposal.rationale,
                )
                active_ledger = active_ledger.append(rec)
                last_feedback = None

                if len(accepted_candidates) >= budget.max_candidates:
                    break

            if round_accepted > 0:
                # Advance round or terminate if we have sufficient proposals
                break

            current_round += 1

        if not accepted_candidates:
            return (), active_ledger, True, "AGENT_PROPOSALS_EXHAUSTED_OR_EMPTY"

        return tuple(accepted_candidates), active_ledger, False, None
