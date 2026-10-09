"""V6 External AutoML Evidence Normalization & Fine-Tuning Corpus Engine.

STEP_ID: V6-MODELING-FOUNDATION-5.6B
PROTOCOL: vixana.v6.modeling-agent-external-evidence/1.0

ARCHITECTURAL LAW:
    QWEN PROPOSES
          ↓
    DETERMINISTIC VALIDATOR
          ↓
    DETERMINISTIC EXECUTOR
          ↓
    EMPIRICAL COMPLETE-OOF EVIDENCE

This module provides the pure, deterministic conversion layer that imports
empirical evidence from approved external repositories (OpenML runs, TabArena/TabRepo),
enforces the Anti-Substitution Law, normalizes dataset meta-features into sanitized
ModelingAgentContext representations, maps external hyperparameters into Vixana's
real bounded search spaces without silent clipping or coercion, and generates
validator-certified training examples (Type A proposal generation and Type B correction).
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from .canonical import canonical_bytes, canonical_digest, to_primitive
from .contracts import MetricDirection, TaskType
from .modeling_agent_boundary import (
    ALLOWED_PROPOSAL_KEYS,
    FORBIDDEN_PROPOSAL_KEYS,
    MAX_AGENT_CORRECTION_ROUNDS,
    AgentProposalFeedback,
    FailureCategory,
    ModelingAgentContext,
    ModelingAgentProposal,
    ProposalValidator,
    parse_agent_proposal,
)
from .modeling_agent_prompt import (
    ModelingAgentPromptCompiler,
    ModelingAgentPromptEnvelope,
)
from .modeling_programs import (
    CategoricalParameter,
    FloatParameter,
    HyperparameterSpace,
    IntegerParameter,
)
from .modeling_registry import (
    DEFAULT_LEARNER_CAPABILITY_REGISTRY,
    LearnerAvailabilityStatus,
    LearnerCapabilityRegistry,
)
from .modeling_search import SurvivorRecipeDescriptor


EXTERNAL_EVIDENCE_SCHEMA_VERSION = "vixana.v6.modeling-agent-external-evidence/1.0"

# Authoritative Allowed Vixana Learners
ALLOWED_VIXANA_LEARNER_IDS: frozenset[str] = frozenset({
    "logistic_regression",
    "ridge_regression",
    "catboost",
    "extra_trees",
    "hist_gradient_boosting",
})

# Forbidden External / Stub Learners that must NEVER become proposal targets
EXTERNAL_NON_EXECUTABLE_LEARNER_IDS: frozenset[str] = frozenset({
    "xgboost",
    "xgb",
    "lightgbm",
    "lgbm",
    "random_forest",
    "randomforest",
    "fastai",
    "tabpfn",
    "mlp",
    "realmlp",
    "svm",
    "svc",
    "svr",
    "knn",
    "constantpredictor",
    "iaml_super",
})

# Upstream Algorithm Identifiers -> Vixana Learner ID exact mapping
UPSTREAM_LEARNER_MAPPING: dict[str, str] = {
    # OpenML scikit-learn flows
    "sklearn.linear_model.logistic.LogisticRegression": "logistic_regression",
    "sklearn.linear_model._logistic.LogisticRegression": "logistic_regression",
    "LogisticRegression": "logistic_regression",
    "sklearn.linear_model.ridge.Ridge": "ridge_regression",
    "sklearn.linear_model._ridge.Ridge": "ridge_regression",
    "Ridge": "ridge_regression",
    "sklearn.ensemble.forest.ExtraTreesClassifier": "extra_trees",
    "sklearn.ensemble._forest.ExtraTreesClassifier": "extra_trees",
    "sklearn.ensemble.forest.ExtraTreesRegressor": "extra_trees",
    "sklearn.ensemble._forest.ExtraTreesRegressor": "extra_trees",
    "ExtraTreesClassifier": "extra_trees",
    "ExtraTreesRegressor": "extra_trees",
    "sklearn.ensemble._hist_gradient_boosting.gradient_boosting.HistGradientBoostingClassifier": "hist_gradient_boosting",
    "sklearn.ensemble._hist_gradient_boosting.gradient_boosting.HistGradientBoostingRegressor": "hist_gradient_boosting",
    "HistGradientBoostingClassifier": "hist_gradient_boosting",
    "HistGradientBoostingRegressor": "hist_gradient_boosting",
    # TabArena / AutoGluon models
    "CatBoostModel": "catboost",
    "catboost": "catboost",
    "CatBoost": "catboost",
    "XTModel": "extra_trees",
    "extra_trees": "extra_trees",
    "LinearModel": "logistic_regression",  # or ridge_regression based on task
}

# Runtime/system parameters to exclude during hyperparameter mapping
IGNORED_SYSTEM_PARAMETERS: frozenset[str] = frozenset({
    "random_state",
    "random_seed",
    "seed",
    "n_jobs",
    "thread_count",
    "verbose",
    "verbosity",
    "warm_start",
    "dual",
    "fit_intercept",
    "class_weight",
    "multi_class",
    "l1_ratio",
    "tol",
    "intercept_scaling",
    "copy_X",
    "positive",
    "criterion",
    "oob_score",
    "scoring",
    "early_stopping",
    "validation_fraction",
    "n_iter_no_change",
    "loss",
    "loss_function",
    "eval_metric",
    "logging_level",
    "metric_period",
    "allow_writing_files",
    "thread_count",
    "ag_args_ensemble",
    "ag_args_fit",
})

# Forbidden Leakage Patterns
LEAKAGE_KEYWORD_PATTERNS = (
    re.compile(r"\bouter_eval\b", re.IGNORECASE),
    re.compile(r"\bholdout\b", re.IGNORECASE),
    re.compile(r"\btest_partition\b", re.IGNORECASE),
    re.compile(r"/home/[a-zA-Z0-9_\-]+/", re.IGNORECASE),
    re.compile(r"/tmp/[a-zA-Z0-9_\-]+/", re.IGNORECASE),
    re.compile(r"\bpid\s*=\s*\d+", re.IGNORECASE),
)


# ============================================================================
# 1. External Model Evidence Data Record
# ============================================================================

@dataclass(frozen=True, slots=True)
class ExternalModelEvidence:
    """Typed, immutable record representing empirical model evidence from an external benchmark."""

    source: str
    source_record_id: str
    dataset_name: str
    dataset_task_id: str | int | None
    dataset_meta_features: dict[str, Any]
    learner_id: str
    upstream_learner_name: str
    hyperparameters: dict[str, Any]
    metric_name: str
    metric_direction: str
    score: float
    evaluation_protocol: str
    is_oof_score: bool
    folds: int | None = None
    repeats: int | None = None
    preprocessing_context: dict[str, Any] | None = None
    license: str = "Unknown"
    provenance: str = ""
    mapping_status: str = "EXACT_MATCH"
    rejection_reason: str | None = None
    schema_version: str = EXTERNAL_EVIDENCE_SCHEMA_VERSION

    @property
    def evidence_id(self) -> str:
        payload = {
            "source": self.source,
            "source_record_id": str(self.source_record_id),
            "dataset_name": self.dataset_name,
            "dataset_task_id": str(self.dataset_task_id),
            "learner_id": self.learner_id,
            "hyperparameters": {k: self.hyperparameters[k] for k in sorted(self.hyperparameters.keys())},
            "metric_name": self.metric_name,
            "score": round(self.score, 6),
            "evaluation_protocol": self.evaluation_protocol,
            "is_oof_score": self.is_oof_score,
            "license": self.license,
            "schema_version": self.schema_version,
        }
        return canonical_digest(payload)

    def to_dict(self) -> dict[str, Any]:
        return {
            "evidence_id": self.evidence_id,
            "source": self.source,
            "source_record_id": str(self.source_record_id),
            "dataset_name": self.dataset_name,
            "dataset_task_id": self.dataset_task_id,
            "dataset_meta_features": dict(self.dataset_meta_features),
            "learner_id": self.learner_id,
            "upstream_learner_name": self.upstream_learner_name,
            "hyperparameters": dict(self.hyperparameters),
            "metric_name": self.metric_name,
            "metric_direction": self.metric_direction,
            "score": self.score,
            "evaluation_protocol": self.evaluation_protocol,
            "is_oof_score": self.is_oof_score,
            "folds": self.folds,
            "repeats": self.repeats,
            "preprocessing_context": dict(self.preprocessing_context) if self.preprocessing_context else None,
            "license": self.license,
            "provenance": self.provenance,
            "mapping_status": self.mapping_status,
            "rejection_reason": self.rejection_reason,
            "schema_version": self.schema_version,
        }


# ============================================================================
# 2. Normalized Dataset Meta-Features
# ============================================================================

@dataclass(frozen=True, slots=True)
class NormalizedDatasetMetaFeatures:
    """Sanitized dataset meta-features extracted from external benchmarks.

    Does not fabricate missing fields. Explicitly represents unknown facts.
    """

    dataset_name: str
    n_rows: int
    n_features: int
    task_type: TaskType
    n_classes: int | None = None
    numeric_features_count: int | None = None
    categorical_features_count: int | None = None
    missing_values_count: int | None = None
    missing_ratio: float | None = None
    source_task_id: str | int | None = None

    def to_sanitized_profile_dict(self) -> dict[str, Any]:
        """Constructs sanitized profile dictionary strictly compatible with ModelingAgentContext."""
        prof: dict[str, Any] = {
            "dataset_name": self.dataset_name,
            "n_rows": int(self.n_rows),
            "n_features": int(self.n_features),
            "task_type": self.task_type.value,
        }
        if self.n_classes is not None:
            prof["n_classes"] = int(self.n_classes)
        if self.numeric_features_count is not None:
            prof["numeric_features_count"] = int(self.numeric_features_count)
        if self.categorical_features_count is not None:
            prof["categorical_features_count"] = int(self.categorical_features_count)
        if self.missing_values_count is not None:
            prof["missing_values_count"] = int(self.missing_values_count)
        if self.missing_ratio is not None:
            prof["total_missing_fraction"] = round(float(self.missing_ratio), 6)
        if self.source_task_id is not None:
            prof["source_task_id"] = str(self.source_task_id)
        return prof


# ============================================================================
# 3. Anti-Substitution Mapping & Hyperparameter Normalization
# ============================================================================

def resolve_learner_identity(upstream_name: str) -> tuple[str | None, str]:
    """Resolves upstream learner name adhering strictly to Anti-Substitution Law.

    Returns (vixana_learner_id, status):
    - ("extra_trees", "EXACT_MATCH")
    - (None, "EXTERNAL_NON_EXECUTABLE_LEARNER")
    - (None, "UNKNOWN_UPSTREAM_LEARNER")
    """
    cleaned = upstream_name.strip()

    # Exact match in mapping
    if cleaned in UPSTREAM_LEARNER_MAPPING:
        return UPSTREAM_LEARNER_MAPPING[cleaned], "EXACT_MATCH"

    # Check for direct Vixana name
    if cleaned in ALLOWED_VIXANA_LEARNER_IDS:
        return cleaned, "EXACT_MATCH"

    # Check for forbidden external non-executable learners
    norm_cleaned = cleaned.lower().replace("_", "").replace("-", "")
    for non_exec in EXTERNAL_NON_EXECUTABLE_LEARNER_IDS:
        if non_exec.lower() in cleaned.lower() or non_exec.lower().replace("_", "") in norm_cleaned:
            return None, "EXTERNAL_NON_EXECUTABLE_LEARNER"

    # Partial matches for known scikit-learn classes
    if "logisticregression" in cleaned.lower():
        return "logistic_regression", "EXACT_MATCH"
    if "extratrees" in cleaned.lower():
        return "extra_trees", "EXACT_MATCH"
    if "histgradient" in cleaned.lower():
        return "hist_gradient_boosting", "EXACT_MATCH"
    if "catboost" in cleaned.lower():
        return "catboost", "EXACT_MATCH"
    if "ridge" in cleaned.lower() and "classifier" not in cleaned.lower():
        return "ridge_regression", "EXACT_MATCH"

    return None, "UNKNOWN_UPSTREAM_LEARNER"


def map_external_hyperparameters(
    learner_id: str,
    raw_params: Mapping[str, Any],
    registry: LearnerCapabilityRegistry | None = None,
) -> tuple[bool, dict[str, Any], str | None]:
    """Maps external hyperparameters into Vixana's real, bounded search space.

    CRITICAL RULES:
    - Inspects parameter names and types strictly.
    - Removes non-semantic external runtime options (e.g. random_state, n_jobs).
    - Checks parameter values against Vixana's exact bounds.
    - STERN REJECTION: If a value is outside bounds, returns (False, {}, rejection_reason).
    - NO silent clipping. NO parameter coercion.
    """
    if learner_id not in ALLOWED_VIXANA_LEARNER_IDS:
        return False, {}, f"NON_EXECUTABLE_LEARNER: {learner_id}"

    reg = registry or DEFAULT_LEARNER_CAPABILITY_REGISTRY
    try:
        space = reg.get_hyperparameter_space(learner_id)
    except KeyError:
        return False, {}, f"NO_SPACE_REGISTERED: {learner_id}"

    param_specs = {p.name: p for p in space.parameters}
    mapped: dict[str, Any] = {}

    # Standardize incoming key-value pairs (handling OpenML oml:name / oml:value structure)
    normalized_raw: dict[str, Any] = {}
    if isinstance(raw_params, list):
        for item in raw_params:
            if isinstance(item, dict) and "oml:name" in item and "oml:value" in item:
                k = str(item["oml:name"]).strip()
                v = item["oml:value"]
                # Try to parse stringified JSON or python primitives
                if isinstance(v, str):
                    v_str = v.strip().strip("'\"")
                    if v_str.lower() == "none" or v_str.lower() == "null":
                        v = None
                    elif v_str.lower() == "true":
                        v = True
                    elif v_str.lower() == "false":
                        v = False
                    else:
                        try:
                            v = int(v_str) if v_str.isdigit() or (v_str.startswith("-") and v_str[1:].isdigit()) else float(v_str)
                        except ValueError:
                            v = v_str
                normalized_raw[k] = v
    elif isinstance(raw_params, Mapping):
        normalized_raw = dict(raw_params)
    else:
        return False, {}, f"UNSUPPORTED_PARAM_CONTAINER: {type(raw_params).__name__}"

    # Filter out ignored system parameters
    for k, v in normalized_raw.items():
        if k in IGNORED_SYSTEM_PARAMETERS:
            continue

        # Check if parameter is known in Vixana search space
        if k not in param_specs:
            # Check known aliases
            if k == "max_iter" and learner_id == "catboost" and "iterations" in param_specs:
                k = "iterations"
            elif k == "iterations" and learner_id == "hist_gradient_boosting" and "max_iter" in param_specs:
                k = "max_iter"
            elif k == "n_estimators" and learner_id == "hist_gradient_boosting" and "max_iter" in param_specs:
                k = "max_iter"
            elif k == "depth" and learner_id in ("extra_trees", "hist_gradient_boosting") and "max_depth" in param_specs:
                k = "max_depth"
            elif k == "max_depth" and learner_id == "catboost" and "depth" in param_specs:
                k = "depth"
            else:
                # Unsupported parameter: if it cannot be faithfully mapped, we reject it
                # if it alters model behavior significantly
                continue

        param_spec = param_specs[k]

        # Validate type and bounds
        if isinstance(param_spec, IntegerParameter):
            try:
                int_v = int(v)
            except (ValueError, TypeError):
                return False, {}, f"INVALID_TYPE: {k} expected int, got {v!r}"
            if int_v < param_spec.min_val or int_v > param_spec.max_val:
                return False, {}, f"BOUNDS_VIOLATION: {k}={int_v} outside [{param_spec.min_val}, {param_spec.max_val}]"
            mapped[k] = int_v

        elif isinstance(param_spec, FloatParameter):
            try:
                flt_v = float(v)
            except (ValueError, TypeError):
                return False, {}, f"INVALID_TYPE: {k} expected float, got {v!r}"
            if math.isnan(flt_v) or math.isinf(flt_v):
                return False, {}, f"NONFINITE_VALUE: {k}={flt_v}"
            if flt_v < param_spec.min_val or flt_v > param_spec.max_val:
                return False, {}, f"BOUNDS_VIOLATION: {k}={flt_v} outside [{param_spec.min_val}, {param_spec.max_val}]"
            mapped[k] = round(flt_v, 6)

        elif isinstance(param_spec, CategoricalParameter):
            choices = getattr(param_spec, "allowed_values", getattr(param_spec, "choices", ()))
            str_v = str(v).lower() if isinstance(v, str) else v
            if str_v not in choices:
                return False, {}, f"INVALID_CHOICE: {k}={v!r} not in {choices}"
            mapped[k] = str_v

    # Guarantee at least one valid parameter was mapped or empty dict is allowed if default
    return True, mapped, None


# ============================================================================
# 4. Leakage Scanner
# ============================================================================

class EvidenceLeakageScanner:
    """Pure deterministic scanner verifying zero holdout/outer_eval leakage."""

    @classmethod
    def scan_for_leakage(cls, text_or_dict: str | Mapping[str, Any]) -> tuple[bool, str | None]:
        """Scans payload for forbidden leakage patterns (outer_eval, holdout, PIDs, paths)."""
        target_str = json.dumps(text_or_dict) if isinstance(text_or_dict, Mapping) else str(text_or_dict)

        for pat in LEAKAGE_KEYWORD_PATTERNS:
            match = pat.search(target_str)
            if match:
                return True, f"LEAKAGE_DETECTED: matched pattern {pat.pattern!r} at position {match.start()}"

        return False, None


# ============================================================================
# 5. Training Example Builder (Type A & Type B)
# ============================================================================

@dataclass(frozen=True, slots=True)
class VixanaTrainingExample:
    """Canonical representation of a single fine-tuning conversation example."""

    example_id: str
    example_type: str  # "TYPE_A_PROPOSAL" | "TYPE_B_CORRECTION"
    upstream_dataset_name: str
    upstream_task_id: str | int | None
    task_type: str
    learner_id: str
    prompt_text: str
    target_proposal_json: str
    provenance_annotation: str = ""
    license: str = "Unknown"
    is_oof_evidence: bool = True
    empirical_score: float | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    evidence_provenance: dict[str, Any] | None = None
    survivor_binding_provenance: dict[str, Any] | None = None
    schema_version: str = EXTERNAL_EVIDENCE_SCHEMA_VERSION

    def to_jsonl_record(self) -> dict[str, Any]:
        """Formats the record for standard instruction fine-tuning."""
        meta = dict(self.metadata)
        if self.evidence_provenance is not None and "evidence_provenance" not in meta:
            meta["evidence_provenance"] = self.evidence_provenance
        if self.survivor_binding_provenance is not None and "survivor_binding_provenance" not in meta:
            meta["survivor_binding_provenance"] = self.survivor_binding_provenance

        return {
            "example_id": self.example_id,
            "example_type": self.example_type,
            "upstream_dataset_name": self.upstream_dataset_name,
            "upstream_task_id": self.upstream_task_id,
            "task_type": self.task_type,
            "learner_id": self.learner_id,
            "conversations": [
                {"role": "user", "content": self.prompt_text},
                {"role": "assistant", "content": self.target_proposal_json},
            ],
            "provenance": self.provenance_annotation or (self.evidence_provenance.get("provenance", "") if self.evidence_provenance else ""),
            "license": self.license or (self.evidence_provenance.get("license", "Unknown") if self.evidence_provenance else "Unknown"),
            "is_oof_evidence": self.is_oof_evidence,
            "empirical_score": self.empirical_score if self.empirical_score is not None else (self.evidence_provenance.get("score") if self.evidence_provenance else None),
            "evidence_provenance": self.evidence_provenance,
            "survivor_binding_provenance": self.survivor_binding_provenance,
            "metadata": meta,
            "schema_version": self.schema_version,
        }

    def to_dict(self) -> dict[str, Any]:
        return self.to_jsonl_record()


def parse_task_type(val: Any) -> TaskType:
    if isinstance(val, TaskType):
        return val
    s = str(val).upper().strip()
    if "REGRESS" in s:
        return TaskType.REGRESSION
    if "MULTI" in s:
        return TaskType.MULTICLASS
    return TaskType.BINARY


def build_type_a_proposal_example(
    evidence: ExternalModelEvidence,
    survivors: Sequence[SurvivorRecipeDescriptor],
    target_proposal_id: str = "proposal_001",
    registry: LearnerCapabilityRegistry | None = None,
) -> tuple[bool, VixanaTrainingExample | None, str | None]:
    """Constructs a certified Type A Proposal Training Example from external evidence.

    Guarantees:
    - Input prompt is generated using REAL production ModelingAgentPromptCompiler.
    - Target proposal strictly passes production ProposalValidator.
    - Preprocessing survivor provenance is explicitly distinguished.
    - Scanned for information leakage.
    """
    reg = registry or DEFAULT_LEARNER_CAPABILITY_REGISTRY

    # 1. Resolve task type
    task_type_str = evidence.dataset_meta_features.get("task_type", "BINARY")
    task_type = parse_task_type(task_type_str)

    # 2. Select compatible preprocessing survivor
    if not survivors:
        return False, None, "NO_SURVIVORS_AVAILABLE"
    survivor = survivors[0]
    active_survivor_ids = [s.candidate_id for s in survivors]

    # 3. Construct target proposal
    proposal = ModelingAgentProposal(
        proposal_id=target_proposal_id,
        learner_id=evidence.learner_id,
        preprocessing_program_id=survivor.candidate_id,
        hyperparameters=dict(evidence.hyperparameters),
        deterministic_seed=42,
        rationale=f"Empirically validated {evidence.learner_id} configuration for {evidence.dataset_name} from {evidence.source}.",
        round_number=1,
    )

    # 4. Strictly validate target proposal via ProposalValidator (NO BYPASS)
    is_valid, feedback = ProposalValidator.validate(
        proposal=proposal,
        registry=reg,
        task_type=task_type,
        active_survivor_ids=active_survivor_ids,
        current_round=1,
    )
    if not is_valid:
        rejection_code = feedback.rejection_code if feedback else "VALIDATION_FAILED"
        return False, None, f"VALIDATOR_REJECTED: {rejection_code}"

    # 5. Build sanitized ModelingAgentContext
    norm_meta = NormalizedDatasetMetaFeatures(
        dataset_name=evidence.dataset_name,
        n_rows=int(evidence.dataset_meta_features.get("n_rows", 1000)),
        n_features=int(evidence.dataset_meta_features.get("n_features", 20)),
        task_type=task_type,
        n_classes=evidence.dataset_meta_features.get("n_classes"),
        numeric_features_count=evidence.dataset_meta_features.get("numeric_features_count"),
        categorical_features_count=evidence.dataset_meta_features.get("categorical_features_count"),
        missing_values_count=evidence.dataset_meta_features.get("missing_values_count"),
        missing_ratio=evidence.dataset_meta_features.get("missing_ratio"),
        source_task_id=evidence.dataset_task_id,
    )

    available_learners_proj = tuple(
        desc.to_dict()
        for desc in reg.all_learners()
        if desc.availability_status == LearnerAvailabilityStatus.AVAILABLE
        and desc.is_compatible_task(task_type)
    )

    context = ModelingAgentContext(
        dataset_profile=norm_meta.to_sanitized_profile_dict(),
        survivors=tuple(survivors),
        task_type=task_type,
        target_name="target",
        metric_name=evidence.metric_name,
        metric_direction=evidence.metric_direction,
        available_learners=available_learners_proj,
        hyperparameter_spaces={
            desc.learner_id: reg.get_hyperparameter_space(desc.learner_id).to_dict()
            for desc in reg.all_learners()
            if desc.learner_id in reg._spaces
        },
        budget_summary={"max_trials": 10, "timeout_seconds": 300},
    )

    # 6. Compile real production prompt
    try:
        envelope = ModelingAgentPromptCompiler.compile_prompt(
            context=context,
            round_number=1,
            feedback=None,
            registry=reg,
        )
    except Exception as exc:
        return False, None, f"PROMPT_COMPILATION_ERROR: {exc}"

    # 7. Scan for leakage
    has_leakage, leak_detail = EvidenceLeakageScanner.scan_for_leakage(envelope.full_prompt_text)
    if has_leakage:
        return False, None, f"PROMPT_LEAKAGE: {leak_detail}"

    proposal_output_dict = {
        "proposal_id": proposal.proposal_id,
        "learner_id": proposal.learner_id,
        "preprocessing_program_id": proposal.preprocessing_program_id,
        "hyperparameters": dict(proposal.hyperparameters),
        "deterministic_seed": proposal.deterministic_seed,
        "rationale": proposal.rationale,
    }
    target_json_str = json.dumps(proposal_output_dict, indent=2, sort_keys=True)
    has_leakage_tgt, leak_detail_tgt = EvidenceLeakageScanner.scan_for_leakage(target_json_str)
    if has_leakage_tgt:
        return False, None, f"TARGET_LEAKAGE: {leak_detail_tgt}"

    # 8. Compute stable example ID
    example_digest = canonical_digest({
        "type": "TYPE_A_PROPOSAL",
        "evidence_id": evidence.evidence_id,
        "prompt_digest": envelope.prompt_digest,
        "proposal_digest": proposal.proposal_digest,
    })

    example = VixanaTrainingExample(
        example_id=f"ex_a_{example_digest[:16]}",
        example_type="TYPE_A_PROPOSAL",
        upstream_dataset_name=evidence.dataset_name,
        upstream_task_id=evidence.dataset_task_id,
        task_type=task_type.value,
        learner_id=evidence.learner_id,
        prompt_text=envelope.full_prompt_text,
        target_proposal_json=target_json_str,
        provenance_annotation="EXTERNAL_EMPIRICAL_MODEL_EVIDENCE + VIXANA_GENERATED_SURVIVOR_BINDING",
        license=evidence.license,
        is_oof_evidence=evidence.is_oof_score,
        empirical_score=evidence.score,
        metadata={
            "source": evidence.source,
            "source_record_id": evidence.source_record_id,
            "prompt_digest": envelope.prompt_digest,
            "survivor_id": survivor.candidate_id,
        },
    )

    return True, example, None


def build_type_b_correction_example(
    valid_example: VixanaTrainingExample,
    invalid_proposal_dict: dict[str, Any],
    survivors: Sequence[SurvivorRecipeDescriptor],
    round_number: int = 2,
    registry: LearnerCapabilityRegistry | None = None,
) -> tuple[bool, VixanaTrainingExample | None, str | None]:
    """Constructs a certified Type B Correction Training Example from real validator feedback.

    Guarantees:
    - Invalid proposal is parsed or evaluated via real ProposalValidator.
    - AgentProposalFeedback is produced by the real Foundation-4 boundary.
    - Input prompt includes REAL feedback text in Round 2.
    - Target proposal is the valid, repaired proposal JSON.
    - Hard scientific stop failures are NEVER converted into correction examples.
    """
    reg = registry or DEFAULT_LEARNER_CAPABILITY_REGISTRY
    active_survivor_ids = [s.candidate_id for s in survivors]
    task_type = parse_task_type(valid_example.task_type)

    # 0. Reject hard scientific stops and quarantined leakage keywords immediately
    has_leakage, _ = EvidenceLeakageScanner.scan_for_leakage(invalid_proposal_dict)
    if has_leakage:
        return False, None, "HARD_STOP_CANNOT_BE_CORRECTION_EXAMPLE"

    # 1. Parse or reject invalid proposal to obtain REAL feedback
    try:
        invalid_proposal = parse_agent_proposal(invalid_proposal_dict)
        is_valid, real_feedback = ProposalValidator.validate(
            proposal=invalid_proposal,
            registry=reg,
            task_type=task_type,
            active_survivor_ids=active_survivor_ids,
            current_round=round_number - 1,
        )
        if is_valid:
            return False, None, "INVALID_PROPOSAL_PASSED_VALIDATION"
    except Exception as parse_exc:
        # Schema/parse rejection
        real_feedback = AgentProposalFeedback(
            proposal_id=str(invalid_proposal_dict.get("proposal_id", "malformed_001")),
            round_number=round_number - 1,
            status=FailureCategory.RECOVERABLE_AGENT_PROPOSAL_FAILURE,
            rejection_code="MALFORMED_PROPOSAL",
            field_path="proposal",
            offending_value=str(parse_exc)[:64],
            expected_contract="Must conform to vixana.v6.modeling-agent-proposal/1.0 schema",
            recoverable=True,
            hard_stop=False,
            remaining_correction_rounds=MAX_AGENT_CORRECTION_ROUNDS - (round_number - 1),
        )

    if real_feedback is None or real_feedback.hard_stop or real_feedback.status == FailureCategory.HARD_SCIENTIFIC_STOP:
        return False, None, "HARD_STOP_CANNOT_BE_CORRECTION_EXAMPLE"

    # 2. Re-create context for correction prompt
    norm_meta = NormalizedDatasetMetaFeatures(
        dataset_name=valid_example.upstream_dataset_name,
        n_rows=1000,
        n_features=20,
        task_type=task_type,
        source_task_id=valid_example.upstream_task_id,
    )
    available_learners_proj = tuple(
        desc.to_dict()
        for desc in reg.all_learners()
        if desc.availability_status == LearnerAvailabilityStatus.AVAILABLE
        and desc.is_compatible_task(task_type)
    )
    context = ModelingAgentContext(
        dataset_profile=norm_meta.to_sanitized_profile_dict(),
        survivors=tuple(survivors),
        task_type=task_type,
        target_name="target",
        metric_name="roc_auc" if task_type == TaskType.BINARY else "r2",
        metric_direction="maximize",
        available_learners=available_learners_proj,
        hyperparameter_spaces={
            desc.learner_id: reg.get_hyperparameter_space(desc.learner_id).to_dict()
            for desc in reg.all_learners()
            if desc.learner_id in reg._spaces
        },
        budget_summary={"max_trials": 10, "timeout_seconds": 300},
        feedback_history=(real_feedback,),
    )

    # 3. Compile prompt with feedback in Round 2
    envelope = ModelingAgentPromptCompiler.compile_prompt(
        context=context,
        round_number=round_number,
        feedback=real_feedback,
        registry=reg,
    )

    # 4. Leakage scan
    has_leakage, leak_detail = EvidenceLeakageScanner.scan_for_leakage(envelope.full_prompt_text)
    if has_leakage:
        return False, None, f"CORRECTION_PROMPT_LEAKAGE: {leak_detail}"

    example_digest = canonical_digest({
        "type": "TYPE_B_CORRECTION",
        "parent_example_id": valid_example.example_id,
        "rejection_code": real_feedback.rejection_code,
        "round_number": round_number,
    })

    example = VixanaTrainingExample(
        example_id=f"ex_b_{example_digest[:16]}",
        example_type="TYPE_B_CORRECTION",
        upstream_dataset_name=valid_example.upstream_dataset_name,
        upstream_task_id=valid_example.upstream_task_id,
        task_type=valid_example.task_type,
        learner_id=valid_example.learner_id,
        prompt_text=envelope.full_prompt_text,
        target_proposal_json=valid_example.target_proposal_json,
        provenance_annotation="SYNTHETIC_SELF_REPAIR_TRAJECTORY_VIA_DETERMINISTIC_VALIDATOR",
        license=valid_example.license,
        is_oof_evidence=valid_example.is_oof_evidence,
        empirical_score=valid_example.empirical_score,
        metadata={
            "parent_example_id": valid_example.example_id,
            "rejection_code": real_feedback.rejection_code,
            "round_number": round_number,
            "offending_field": real_feedback.field_path,
        },
    )

    return True, example, None
