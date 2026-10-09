"""V6 Pure Deterministic Modeling-Agent Prompt Compiler.

STEP_ID: V6-MODELING-FOUNDATION-5.2
PROTOCOL: vixana.v6.modeling-agent-prompt/1.0

ARCHITECTURAL LAW:
    MODELING AGENT PROPOSES
              ↓
    DETERMINISTIC SYSTEM VALIDATES
              ↓
    DETERMINISTIC SYSTEM EXECUTES
              ↓
    EMPIRICAL COMPLETE-OOF EVIDENCE DECIDES

The prompt compiler is a pure, side-effect-free, network-free, and filesystem-free
layer that translates an authorized ModelingAgentContext and optional AgentProposalFeedback
into an immutable, canonical prompt presented to the future Modeling-Qwen provider.

QUARANTINE RULES:
- outer_eval rows, labels, predictions, and metrics are STRICTLY PROHIBITED.
- Raw inner-CV split row IDs and unmasked identifiers are STRICTLY PROHIBITED.
- Filesystem paths, worker PIDs, and runtime telemetry (peak RSS, wall-clock time) are PROHIBITED.
- STUB learners (lightgbm, xgboost, random_forest) are NEVER exposed as executable options.
- The agent is explicitly informed that it is an UNTRUSTED PROPOSAL GENERATOR with ZERO execution,
  validation, complexity, or winner-selection authority.
- HARD_SCIENTIFIC_STOP events HALT the pipeline immediately and can NEVER be transformed into
  correction prompts.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from .canonical import canonical_bytes, canonical_digest
from .contracts import TaskType
from .modeling_agent_boundary import (
    MAX_AGENT_CORRECTION_ROUNDS,
    AgentProposalFeedback,
    FailureCategory,
    HardScientificStopError,
    ModelingAgentContext,
    SplitCustodyViolationError,
)
from .modeling_registry import (
    DEFAULT_LEARNER_CAPABILITY_REGISTRY,
    LearnerAvailabilityStatus,
    LearnerCapabilityRegistry,
)

# ============================================================================
# Central Protocol Constants
# ============================================================================

MODELING_AGENT_PROMPT_PROTOCOL_VERSION = "vixana.v6.modeling-agent-prompt/1.0"
PROMPT_ENVELOPE_SCHEMA_VERSION = "vixana.v6.modeling-agent-prompt-envelope/1.0"

# Explicit STUB learners that must never be presented as executable
FORBIDDEN_STUB_LEARNER_IDS: frozenset[str] = frozenset({"lightgbm", "xgboost", "random_forest"})

# Explicit list of control/authority fields prohibited from agent output
PROHIBITED_AGENT_OUTPUT_FIELDS: tuple[str, ...] = (
    "candidate_digest",
    "code",
    "command",
    "cv_score",
    "declared_complexity",
    "evaluation_digest",
    "executable",
    "filesystem_path",
    "oof_score",
    "ranking",
    "winner",
)

# Sensitive patterns that must never appear in prompt text
_QUARANTINE_KEYWORD_PATTERNS = (
    re.compile(r"\bouter_eval\b", re.IGNORECASE),
    re.compile(r"\bholdout\b", re.IGNORECASE),
    re.compile(r"\btest_partition\b", re.IGNORECASE),
)


# ============================================================================
# 1. Prompt Envelope Dataclass
# ============================================================================

@dataclass(frozen=True, slots=True)
class ModelingAgentPromptEnvelope:
    """Frozen, canonical representation of a compiled modeling agent prompt.

    Exposes exact UTF-8 byte length and character count without fabricating fake tokenizer tokens.
    """

    protocol_version: str
    round_number: int
    system_prompt: str
    user_prompt: str
    full_prompt_text: str
    utf8_byte_length: int
    char_count: int
    prompt_digest: str
    schema_version: str = PROMPT_ENVELOPE_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        """Returns stable, primitive representation for RFC 8785 canonicalization."""
        return {
            "char_count": self.char_count,
            "full_prompt_text": self.full_prompt_text,
            "prompt_digest": self.prompt_digest,
            "protocol_version": self.protocol_version,
            "round_number": self.round_number,
            "schema_version": self.schema_version,
            "system_prompt": self.system_prompt,
            "user_prompt": self.user_prompt,
            "utf8_byte_length": self.utf8_byte_length,
        }

    def canonical_bytes(self) -> bytes:
        return canonical_bytes(self.to_dict())

    @property
    def envelope_digest(self) -> str:
        return canonical_digest(self.to_dict())


# ============================================================================
# 2. Pure Deterministic Prompt Compiler
# ============================================================================

class ModelingAgentPromptCompiler:
    """Pure, side-effect-free compiler generating deterministic modeling agent prompts.

    Guarantees:
    - Pure function of authorized inputs.
    - Zero network calls, zero filesystem access, zero subprocess spawning.
    - Strict canonical ordering across all collections.
    - Information quarantine: outer_eval, holdout labels, row IDs, peak RSS are strictly absent.
    - HARD_SCIENTIFIC_STOP cannot be converted into a correction prompt.
    - STUB learners are completely filtered out.
    """

    @classmethod
    def compile_prompt(
        cls,
        context: ModelingAgentContext,
        round_number: int = 1,
        feedback: AgentProposalFeedback | None = None,
        registry: LearnerCapabilityRegistry | None = None,
        protocol_version: str = MODELING_AGENT_PROMPT_PROTOCOL_VERSION,
    ) -> ModelingAgentPromptEnvelope:
        """Compiles a deterministic prompt envelope from context and optional feedback."""
        # 1. Validate round number
        if round_number < 1:
            raise ValueError(f"round_number must be >= 1, got: {round_number}")
        if round_number > MAX_AGENT_CORRECTION_ROUNDS:
            raise ValueError(
                f"round_number ({round_number}) exceeds authoritative ceiling "
                f"MAX_AGENT_CORRECTION_ROUNDS ({MAX_AGENT_CORRECTION_ROUNDS})"
            )

        # 2. Check for Hard Scientific Stop in feedback
        if feedback is not None:
            if feedback.hard_stop or feedback.status == FailureCategory.HARD_SCIENTIFIC_STOP:
                raise HardScientificStopError(
                    f"HARD_SCIENTIFIC_STOP cannot be converted into a correction prompt: {feedback.rejection_code}. "
                    "The pipeline must halt immediately with zero repair and zero fallback."
                )

        # 3. Audit Context for Unauthorized Information
        cls._audit_context_quarantine(context)

        active_registry = registry or DEFAULT_LEARNER_CAPABILITY_REGISTRY

        # 4. Construct Deterministic Sections
        system_prompt = cls._build_system_prompt(protocol_version=protocol_version)
        user_prompt = cls._build_user_prompt(
            context=context,
            round_number=round_number,
            feedback=feedback,
            registry=active_registry,
            protocol_version=protocol_version,
        )

        full_prompt_text = f"{system_prompt}\n\n{user_prompt}"

        # 5. Verify Quarantine on Output Prompt Text
        for pat in _QUARANTINE_KEYWORD_PATTERNS:
            if pat.search(full_prompt_text):
                raise SplitCustodyViolationError(
                    f"Quarantined pattern {pat.pattern!r} leaked into compiled prompt text."
                )

        # 6. Compute Exact Size Accounting and Digest
        prompt_utf8_bytes = full_prompt_text.encode("utf-8")
        utf8_byte_length = len(prompt_utf8_bytes)
        char_count = len(full_prompt_text)
        prompt_digest = hashlib.sha256(prompt_utf8_bytes).hexdigest()

        return ModelingAgentPromptEnvelope(
            protocol_version=protocol_version,
            round_number=round_number,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            full_prompt_text=full_prompt_text,
            utf8_byte_length=utf8_byte_length,
            char_count=char_count,
            prompt_digest=prompt_digest,
        )

    @classmethod
    def _audit_context_quarantine(cls, context: ModelingAgentContext) -> None:
        """Ensures context does not contain forbidden outer_eval or holdout structures."""
        ctx_dict = context.to_dict()

        def _scan(val: Any, path: str = "") -> None:
            if isinstance(val, Mapping):
                for k, v in val.items():
                    k_str = str(k).lower()
                    if "outer_eval" in k_str or "holdout" in k_str:
                        raise SplitCustodyViolationError(
                            f"Forbidden key {k!r} detected in ModelingAgentContext at {path}"
                        )
                    if k_str in ("evaluation_digest", "candidate_digest", "cv_score", "peak_rss", "rss"):
                        raise SplitCustodyViolationError(
                            f"Prohibited scientific/runtime field {k!r} detected in ModelingAgentContext at {path}"
                        )
                    _scan(v, f"{path}.{k}")
            elif isinstance(val, (list, tuple)):
                for idx, item in enumerate(val):
                    _scan(item, f"{path}[{idx}]")
            elif isinstance(val, str):
                for pat in _QUARANTINE_KEYWORD_PATTERNS:
                    if pat.search(val):
                        raise SplitCustodyViolationError(
                            f"Quarantined keyword in string value at {path}: {val[:100]!r}"
                        )

        _scan(ctx_dict, "context")

    @classmethod
    def _build_system_prompt(cls, protocol_version: str) -> str:
        """Builds Section A and Section B: Protocol Identity and Untrusted Agent Authority Limits."""
        prohibited_list = ", ".join(sorted(PROHIBITED_AGENT_OUTPUT_FIELDS))
        return (
            f"=== VIXANA V6 MODELING PROPOSAL PROTOCOL ===\n"
            f"PROTOCOL_VERSION: {protocol_version}\n"
            f"\n"
            f"ROLE & AUTHORITY LIMITATIONS:\n"
            f"You are an UNTRUSTED MODELING PROPOSAL GENERATOR for Vixana V6 AutoML.\n"
            f"You have ZERO execution authority, ZERO access to the filesystem or execution workers,\n"
            f"and ZERO control over model evaluation, candidate validation, ranking, or selection.\n"
            f"Your proposals will be statically validated against learner parameter schemas by a deterministic\n"
            f"compiler, executed in isolated workers, and judged purely by cross-validated out-of-fold evidence.\n"
            f"\n"
            f"PROHIBITED ACTIONS & OUTPUT FIELDS:\n"
            f"- You must NEVER include executable Python code, shell commands, or script fragments.\n"
            f"- You must NEVER include server-controlled authority fields, specifically:\n"
            f"  {prohibited_list}\n"
            f"- You must NEVER attempt to specify model complexity, evaluation digests, or CV scores.\n"
            f"- You must return strictly valid JSON conforming to the requested proposal schema."
        )

    @classmethod
    def _build_user_prompt(
        cls,
        context: ModelingAgentContext,
        round_number: int,
        feedback: AgentProposalFeedback | None,
        registry: LearnerCapabilityRegistry,
        protocol_version: str,
    ) -> str:
        """Constructs canonical user prompt containing development facts, survivors, and bounds."""
        lines: list[str] = []

        # Header / Protocol check
        lines.append(f"=== PROPOSAL REQUEST (ROUND {round_number} OF {MAX_AGENT_CORRECTION_ROUNDS}) ===")
        lines.append(f"PROTOCOL: {protocol_version}")
        lines.append("")

        # Section C: Task Specification
        lines.append("--- SECTION 1: TASK SPECIFICATION ---")
        lines.append(f"Task Type: {context.task_type.value}")
        lines.append(f"Target Column: {context.target_name}")
        lines.append(f"Evaluation Metric: {context.metric_name} (Direction: {context.metric_direction})")
        lines.append("")

        # Section D: Sanitized Dataset Profile Facts
        lines.append("--- SECTION 2: SANITIZED DATASET PROFILE ---")
        prof_dict = (
            context.dataset_profile.to_dict()
            if hasattr(context.dataset_profile, "to_dict")
            else dict(context.dataset_profile)
        )
        # Stably format keys alphabetically
        for k in sorted(prof_dict.keys()):
            v = prof_dict[k]
            # Exclude raw column values or complex arrays
            if isinstance(v, (str, int, float, bool)):
                lines.append(f"- {k}: {v}")
            elif isinstance(v, (list, tuple)) and len(v) <= 10:
                lines.append(f"- {k}: {v}")
            elif isinstance(v, dict) and len(v) <= 10:
                lines.append(f"- {k}: {json.dumps(v, sort_keys=True)}")
        lines.append("")

        # Section E: Available Preprocessing Survivors
        lines.append("--- SECTION 3: AVAILABLE PREPROCESSING SURVIVORS ---")
        lines.append("Your proposals MUST reference one of the following active preprocessing survivor IDs:")
        # Sort survivors deterministically by candidate_id
        sorted_survivors = sorted(context.survivors, key=lambda s: s.candidate_id)
        for s in sorted_survivors:
            lines.append(f"- Preprocessing Program ID: {s.candidate_id}")
            lines.append(f"  Program Digest: {s.program_digest}")
            if s.champion_for_probe_families:
                lines.append(f"  Champion For: {', '.join(sorted(s.champion_for_probe_families))}")
            if s.best_probe_id:
                lines.append(f"  Best Probe Model: {s.best_probe_id} (Score: {s.best_metric_value})")
            if s.selection_reason:
                lines.append(f"  Selection Reason: {s.selection_reason}")
        lines.append("")

        # Section F & G: Allowed Learners and Exact Hyperparameter Spaces
        lines.append("--- SECTION 4: EXECUTABLE LEARNERS & HYPERPARAMETER CONTRACTS ---")
        lines.append("Only registered executable learners are allowed. STUB learners are strictly prohibited.")
        lines.append("Parameter bounds are enforced strictly without clipping or coercion.")

        # Stably iterate over active available learners from registry, excluding STUBs
        available_learners = [
            desc for desc in registry.all_learners()
            if desc.availability_status == LearnerAvailabilityStatus.AVAILABLE
            and desc.learner_id not in FORBIDDEN_STUB_LEARNER_IDS
            and desc.is_compatible_task(context.task_type)
        ]
        sorted_learners = sorted(available_learners, key=lambda d: d.learner_id)

        for desc in sorted_learners:
            lines.append(f"\nLearner ID: {desc.learner_id}")
            lines.append(f"  Display Name: {desc.display_name}")
            lines.append(f"  Implementation: {desc.implementation_id}")
            lines.append(f"  Supports Probability: {desc.probability_support}")
            lines.append(f"  Supports Sparse: {desc.supports_sparse}")
            lines.append(f"  Supports Native Categorical: {desc.supports_native_categorical}")

            try:
                space = registry.get_hyperparameter_space(desc.learner_id)
                lines.append("  Declared Hyperparameters:")
                for p_name in sorted(space.parameter_names):
                    param = space.get_parameter(p_name)
                    if param is None:
                        continue
                    p_type = param.param_type.value.lower()
                    if p_type in ("integer", "float"):
                        min_v = getattr(param, "min_val", None)
                        max_v = getattr(param, "max_val", None)
                        lines.append(
                            f"    - {p_name} ({p_type}): default={param.default}, "
                            f"min={min_v}, max={max_v}"
                        )
                    elif p_type == "categorical":
                        choices = sorted(str(c) for c in (getattr(param, "allowed_values", ()) or ()))
                        lines.append(
                            f"    - {p_name} (categorical): default={param.default}, "
                            f"allowed_values={choices}"
                        )
                    else:
                        lines.append(f"    - {p_name} ({p_type}): default={param.default}")
            except KeyError:
                lines.append("  Declared Hyperparameters: (None declared; default parameters apply)")

        lines.append("")

        # Distinct search states must reach the provider, not only the context digest.
        lines.append("--- RESOURCE BUDGET ---")
        lines.append(json.dumps(context.budget_summary, sort_keys=True, allow_nan=False))
        if context.prior_experiment_summaries:
            lines.append("--- PREVIOUS DEVELOPMENT EXPERIMENTS ---")
            lines.append(json.dumps(context.prior_experiment_summaries, sort_keys=True, allow_nan=False))
        lines.append("")

        # Section H: Previous Correction Feedback (when applicable)
        lines.append("--- SECTION 5: CORRECTION FEEDBACK ---")
        if feedback is not None:
            lines.append("ATTENTION: A proposal in your previous round was REJECTED by the compiler/validator.")
            lines.append("Correct the error according to the structured feedback below:")
            lines.append(f"- Rejected Proposal ID: {feedback.proposal_id}")
            lines.append(f"- Status: {feedback.status.value}")
            lines.append(f"- Rejection Code: {feedback.rejection_code}")
            lines.append(f"- Offending Field: {feedback.field_path}")
            if feedback.offending_value is not None:
                lines.append(f"- Offending Value: {feedback.offending_value}")
            lines.append(f"- Expected Contract: {feedback.expected_contract}")
            lines.append(f"- Remaining Correction Rounds: {feedback.remaining_correction_rounds}")
        else:
            lines.append("No previous rejection feedback. This is the initial proposal round.")
        lines.append("")

        # Section I: Required Output Schema
        lines.append("--- SECTION 6: REQUIRED OUTPUT SCHEMA ---")
        lines.append("Respond with a SINGLE JSON object with the following exact structure:")
        sample_json = {
            "proposal_id": "prop_01",
            "learner_id": "hist_gradient_boosting",
            "preprocessing_program_id": sorted_survivors[0].candidate_id if sorted_survivors else "surv_01",
            "hyperparameters": {
                "learning_rate": 0.05,
                "max_iter": 100,
            },
            "deterministic_seed": 42,
            "rationale": "Brief scientific justification for learner and parameter choices based on dataset profile",
        }
        lines.append(json.dumps(sample_json, indent=2, sort_keys=True))
        lines.append("")

        # Section J & K: Prohibited Output Fields and Final Instruction
        lines.append("--- SECTION 7: PROHIBITED FIELDS & FINAL INSTRUCTION ---")
        lines.append(f"PROHIBITED FIELDS: {', '.join(sorted(PROHIBITED_AGENT_OUTPUT_FIELDS))}")
        lines.append("Do NOT include markdown formatting outside the JSON, commentary, or conversational text.")
        lines.append("Respond ONLY with valid JSON.")

        return "\n".join(lines)


# ============================================================================
# 3. Pure Functional API
# ============================================================================

def compile_modeling_agent_prompt(
    context: ModelingAgentContext,
    round_number: int = 1,
    feedback: AgentProposalFeedback | None = None,
    registry: LearnerCapabilityRegistry | None = None,
    protocol_version: str = MODELING_AGENT_PROMPT_PROTOCOL_VERSION,
) -> ModelingAgentPromptEnvelope:
    """Convenience functional wrapper around ModelingAgentPromptCompiler.compile_prompt."""
    return ModelingAgentPromptCompiler.compile_prompt(
        context=context,
        round_number=round_number,
        feedback=feedback,
        registry=registry,
        protocol_version=protocol_version,
    )
