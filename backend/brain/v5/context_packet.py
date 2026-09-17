"""Evidence-Driven Reasoning Contracts — Vixana V5.

This module defines the immutable, manifest-linked contracts that gate every
data-preparation decision in the V5 pipeline.  Nothing executes automatically.

Key types
---------
ContextPacket         Redacted dataset facts passed to all Stage 1–3 agents.
AgentDecision         Typed decision returned by every V5 agent.
FeatureProposal       Proposal created by an agent after a concrete gap is found.
FeatureExperimentResult  OOF comparison result produced after an approved proposal runs.

Privacy rules
-------------
* No raw rows, target values, file paths, credentials, or unique identifiers may
  appear in a ContextPacket.  build_context_packet() enforces this.
* ContextPacketAuditor.audit() raises ValueError if any forbidden content is
  detected in the serialised packet.
"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any, Iterable, Literal, Sequence


# ---------------------------------------------------------------------------
# Privacy / redaction
# ---------------------------------------------------------------------------

_FORBIDDEN_PATTERNS = re.compile(
    r"(?:"
    r"/home/"
    r"|\\\\(?!UNC)"
    r"|\.csv\b"
    r"|\.parquet\b"
    r"|api[_ -]?key"
    r"|token\s*[:=]"
    r"|password\s*[:=]"
    r"|secret\s*[:=]"
    r"|holdout"
    r"|_row_id"
    r"|_exclude_from_oof"
    r"|\buid\b"
    r"|\bguid\b"
    r")",
    re.IGNORECASE,
)


def _redact(text: str) -> str:
    """Replace any forbidden fragment with [REDACTED]."""
    return _FORBIDDEN_PATTERNS.sub("[REDACTED]", str(text))


def _hash_source(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()[:16]


def _canonical_json(value: Any) -> str:
    """Serialise only ordered, JSON-shaped evidence deterministically."""
    def normalise(item: Any) -> Any:
        if isinstance(item, dict):
            return {str(key): normalise(item[key]) for key in sorted(item, key=str)}
        if isinstance(item, (list, tuple)):
            return [normalise(entry) for entry in item]
        if isinstance(item, set):
            raise EvidenceAuditFailed("unordered sets are not valid evidence input")
        if item is None or isinstance(item, (str, int, float, bool)):
            return item
        raise EvidenceAuditFailed(
            f"unsupported evidence input type: {type(item).__name__}"
        )

    return json.dumps(normalise(value), sort_keys=True, separators=(",", ":"))


def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()[:16]


def _contains_forbidden(value: Any) -> bool:
    """Inspect source text before redaction without retaining that text."""
    if isinstance(value, dict):
        return any(_contains_forbidden(key) or _contains_forbidden(item)
                   for key, item in value.items())
    if isinstance(value, (list, tuple, set)):
        return any(_contains_forbidden(item) for item in value)
    return isinstance(value, str) and _FORBIDDEN_PATTERNS.search(value) is not None


# ---------------------------------------------------------------------------
# Decision type literals
# ---------------------------------------------------------------------------

DecisionKind = Literal[
    "continue_local",
    "no_change_needed",
    "research_needed",
    "feature_proposal",
    "reject",
]

ProposalKind = Literal[
    "derived_formula",
    "bounded_synthetic",
    "external_enrichment",
]

ProposalStatus = Literal[
    "research_only",
    "pending_user_approval",
    "approved",
    "rejected",
    "validated",
    "failed",
]


# ---------------------------------------------------------------------------
# ContextPacket
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ContextPacket:
    """Redacted, manifest-linked context delivered to every V5 agent.

    Contains only aggregate, anonymous facts — never raw rows, paths, or
    credentials.
    """

    # Identity
    packet_id: str
    source_hashes: dict[str, str]  # {"dataset": sha16, "doc_N": sha16, ...}

    # Task / schema facts
    task_type: str                  # "binary" | "multiclass" | "regression"
    row_bucket: str                 # "tiny" | "small" | "medium" | "large"
    column_bucket: str              # "narrow" | "moderate" | "wide"
    numeric_count: int
    categorical_count: int
    missing_bucket: str             # "none" | "low" | "moderate" | "high"
    class_support_buckets: dict[str, str]   # {"classes": "binary", "minority": "lt_50"}
    anonymous_columns: list[dict[str, Any]] # [{"id": "c1", "dtype": "numeric", ...}]

    # Domain hypotheses inferred from profile / Sherlock
    domain_hypotheses: list[str]
    units_detected: list[str]
    entities_detected: list[str]

    # Summarised uploaded-document findings (redacted, no raw content)
    document_summaries: list[str]

    # Prior attempt summary (from HypothesisLedger)
    prior_attempt_count: int
    prior_best_metric: float
    prior_strategies_tried: list[str]

    # Constraints inferred from documents
    document_constraints: list[str]
    prior_observations: list[str]

    # Audit metadata
    relevance_decision: str         # "relevant" | "not_relevant" | "uncertain"
    confidence: float               # 0–1
    redaction_applied: bool
    parser_warnings: list[str]
    unsupported_format_warnings: list[str]
    redacted_source_content_detected: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_briefing_text(self) -> str:
        """Compact text representation safe to pass to agent prompts."""
        col_names = [str(c.get("name") or c.get("id")) for c in self.anonymous_columns]
        cols_summary = ", ".join(col_names[:25])
        if len(col_names) > 25:
            cols_summary += f" ... (+{len(col_names) - 25} more)"
        lines = [
            f"CONTEXT PACKET [{self.packet_id}]",
            f"Task: {self.task_type} | Rows: {self.row_bucket} | Cols: {self.column_bucket}",
            f"Columns: {cols_summary}",
            f"Numeric cols: {self.numeric_count} | Categorical cols: {self.categorical_count}",
            f"Missingness: {self.missing_bucket} | Class support: {self.class_support_buckets}",
            f"Domain hypotheses: {'; '.join(self.domain_hypotheses[:5]) or 'none'}",
            f"Prior attempts: {self.prior_attempt_count} | Best metric so far: {self.prior_best_metric:.4f}",
            f"Strategies already tried: {', '.join(self.prior_strategies_tried[:8]) or 'none'}",
        ]
        if self.document_summaries:
            lines.append(f"Document findings: {'; '.join(self.document_summaries[:3])}")
        if self.document_constraints:
            lines.append(f"Constraints: {'; '.join(self.document_constraints[:3])}")
        return "\n".join(lines)


class EvidenceAuditFailed(ValueError):
    """Evidence cannot safely cross the ContextPacket-to-agent boundary."""


@dataclass(kw_only=True)
class EvidenceBundle:
    """The canonical, bounded evidence artifact supplied to an agent."""

    bundle_id: str
    study_digest: str
    stage: str
    parent_decision_id: str | None = None
    schema_version: str = "1.0.0"
    manifest_summary: dict[str, Any] = field(default_factory=dict)
    current_state: dict[str, Any] = field(default_factory=dict)
    artifacts: list[dict[str, Any]] = field(default_factory=list)
    trial_tables: list[dict[str, Any]] = field(default_factory=list)
    known_constraints: list[str] = field(default_factory=list)
    contradictions: list[dict[str, Any]] = field(default_factory=list)
    missing_evidence: list[dict[str, Any]] = field(default_factory=list)
    retrieval_trace: list[dict[str, Any]] = field(default_factory=list)
    protected_fields_present: bool = False

    def __post_init__(self) -> None:
        for field_name in ("bundle_id", "study_digest", "stage"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value:
                raise ValueError(f"EvidenceBundle.{field_name} is required.")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


ELIGIBLE_RESEARCH_AGENTS: set[str] = {
    "Sherlock",
    "SherlockLeadAgent",
    "DataEnrichmentAgent",
    "S2Debater",
    "HPOAgent",
    "AdvancedLabAgent",
    "CodeLabAgent",
    "SearchAgent",
    "S3Search",
    "Stage1DataCouncil",
    "Stage2ModelCouncil",
    "Stage3AdvancedLab",
}




# ---------------------------------------------------------------------------
# AgentDecision
# ---------------------------------------------------------------------------

@dataclass(kw_only=True)
class AgentDecision:
    """Typed, auditable decision returned by every V5 agent council member."""

    # §5.1 identity and execution fields
    decision_id: str
    study_digest: str = ""
    stage: str
    parent_decision_id: str | None = None
    schema_version: str = "1.0.0"
    selected_action: str = ""
    evidence_ids: list[str] = field(default_factory=list)
    verifier_result_ids: list[str] = field(default_factory=list)
    uncertainty: str = ""
    reason_code: str = ""
    next_task: str | None = None
    memory_candidates: list[str] = field(default_factory=list)

    # Existing V5 decision payload
    packet_id: str
    agent_name: str
    decision: DecisionKind

    # Evidence
    evidence_refs: list[str] = field(default_factory=list)  # ids/keys from ContextPacket fields
    observed_gap: str = "none"                         # what concrete gap was identified (or "none")
    hypothesis: str = ""                                # inferred cause of the gap
    alternatives_considered: list[str] = field(default_factory=list)  # other decisions that were weighed

    # Confidence and risk
    confidence: float = 0.0             # 0–1
    expected_generalization_benefit: str = ""
    leakage_assessment: str = "none"   # "none" | "low_risk" | "moderate_risk"
    fold_safety_confirmed: bool = False

    # Research request (generalized multi-agent search gate)
    requests_research: bool = False
    research_reason_code: str | None = None  # must be in VALID_REASON_CODES
    research_question: str | None = None      # bounded 18-300 chars

    # Proposal / experiment plan (only populated when decision requires it)
    proposal_id: str | None = None
    proposal_ids_considered: list[str] = field(default_factory=list)
    experiment_plan: str = ""
    stop_condition: str = ""

    # Fallback tracking
    fallback_reason: str | None = None  # set when agent fell back to local schema

    # Prompt-boundary evidence.  These fields are additive so historical
    # decisions and consumers preserve their existing semantics.
    context_truncated: bool = False
    context_estimated_tokens: int = 0
    context_budget_tokens: int = 0

    def __post_init__(self) -> None:
        for field_name in ("decision_id", "packet_id", "agent_name", "stage", "decision"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value:
                raise ValueError(f"AgentDecision.{field_name} is required.")
        # A decision is exactly one of: a root (None) or a child (a non-empty id).
        if self.parent_decision_id is not None and (
            not isinstance(self.parent_decision_id, str)
            or not self.parent_decision_id.strip()
        ):
            raise ValueError(
                "AgentDecision.parent_decision_id must be None for a root "
                "or a non-empty string id for a child."
            )
        if not isinstance(self.proposal_ids_considered, list):
            raise ValueError("AgentDecision.proposal_ids_considered must be a list of string ids.")
        if any(
            not isinstance(proposal_id, str) or not proposal_id
            for proposal_id in self.proposal_ids_considered
        ):
            raise ValueError("AgentDecision.proposal_ids_considered must contain non-empty string ids.")
        if len(set(self.proposal_ids_considered)) != len(self.proposal_ids_considered):
            raise ValueError("AgentDecision.proposal_ids_considered must not contain duplicate ids.")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def fallback(
        cls,
        agent_name: str,
        stage: str,
        packet_id: str,
        reason: str,
        *,
        parent_decision_id: str | None = None,
    ) -> "AgentDecision":
        """Create a safe fallback decision when LLM output is malformed."""
        return cls(
            decision_id=f"ad_{uuid.uuid4().hex[:8]}",
            packet_id=packet_id,
            agent_name=agent_name,
            stage=stage,
            parent_decision_id=parent_decision_id,
            decision="continue_local",
            evidence_refs=[],
            observed_gap="none",
            hypothesis="malformed_agent_output",
            alternatives_considered=[],
            confidence=0.0,
            uncertainty="agent output was malformed; fell back to deterministic local behavior",
            expected_generalization_benefit="none",
            leakage_assessment="none",
            fold_safety_confirmed=True,
            fallback_reason=reason,
        )


# ---------------------------------------------------------------------------
# Agent handoff contracts (§5.1)
# ---------------------------------------------------------------------------

@dataclass
class TaskEnvelope:
    """The bounded task supplied to a specialist in the §8.1 handoff."""

    task_id: str = ""
    study_digest: str = ""
    parent_decision_id: str | None = None
    schema_version: str = "1.0.0"
    objective: str = ""
    stage: str = ""
    allowed_actions: list[str] = field(default_factory=list)
    evidence_query: dict[str, Any] = field(default_factory=dict)
    tool_budget: dict[str, Any] = field(default_factory=dict)
    reasoning_budget: dict[str, Any] = field(default_factory=dict)
    stop_conditions: list[str] = field(default_factory=list)
    privacy_scope: Literal["local", "redacted", "protected-denied"] = "local"
    deadline_or_cancellation: str | None = None


@dataclass(kw_only=True)
class Observation:
    """An immutable, privacy-scoped outcome of a requested tool action."""

    observation_id: str
    evidence_id: str
    tool_request_id: str = ""
    task_id: str
    payload_summary: str = ""
    outcome: Literal["succeeded", "failed", "timed_out", "refused"]
    privacy_scope: Literal["local", "redacted", "protected-denied"] = "local"
    immutable: bool = True
    study_digest: str = ""
    stage: str = ""
    parent_decision_id: str | None = None
    schema_version: str = "1.0.0"

    def __post_init__(self) -> None:
        for field_name in ("observation_id", "evidence_id", "task_id", "outcome", "study_digest"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value:
                raise ValueError(f"Observation.{field_name} is required.")


@dataclass(kw_only=True)
class VerifierResult:
    """The typed, evidence-linked verdict produced by a verifier."""

    verifier_result_id: str
    verifier_id: str
    role_version: str = ""
    proposal_id: str
    verdict: Literal["pass", "fail", "inconclusive", "repair_requested"]
    evidence_ids: list[str] = field(default_factory=list)
    findings: list[dict[str, Any]] = field(default_factory=list)
    uncertainty: str = ""
    reason_code: str = ""
    study_digest: str = ""
    stage: str = ""
    parent_decision_id: str | None = None
    schema_version: str = "1.0.0"

    def __post_init__(self) -> None:
        for field_name in ("verifier_result_id", "verifier_id", "proposal_id", "verdict"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value:
                raise ValueError(f"VerifierResult.{field_name} is required.")


@dataclass(kw_only=True)
class AgentProfile:
    """A bounded role definition for a V5 agent."""

    agent_id: str
    role_version: str
    purpose: str
    allowed_input_schemas: list[str] = field(default_factory=list)
    allowed_evidence_classes: list[str] = field(default_factory=list)
    allowed_tools: list[str] = field(default_factory=list)
    forbidden_tools: list[str] = field(default_factory=list)
    output_schema: str = ""
    authority_scope: str
    reasoning_budget: str = ""
    verifiers: list[str] = field(default_factory=list)
    fallback: str = ""
    prompt_digest: str = ""
    model_capability: str = ""

    def __post_init__(self) -> None:
        for field_name in ("agent_id", "role_version", "purpose", "authority_scope"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value:
                raise ValueError(f"AgentProfile.{field_name} is required.")


@dataclass
class Proposal:
    """A typed, evidence-linked proposal in the §8.1 handoff."""

    proposal_id: str = ""
    study_digest: str = ""
    stage: str = ""
    parent_decision_id: str | None = None
    schema_version: str = "1.0.0"
    hypothesis: str = ""
    rationale_claims: list[dict[str, Any]] = field(default_factory=list)
    proposed_action: str = ""
    tool_requests: list[dict[str, Any]] = field(default_factory=list)
    expected_observation: str = ""
    falsification_test: str = ""
    estimated_cost: str = ""
    risk_flags: list[str] = field(default_factory=list)
    stop_condition: str = ""
    confidence: float | str = 0.0


# ---------------------------------------------------------------------------
# FeatureProposal
# ---------------------------------------------------------------------------

@dataclass
class FeatureProposal:
    """Proposal created by an agent when a concrete, validated gap was found."""

    proposal_id: str
    decision_id: str
    packet_id: str
    requester_stage: str
    requester_agent: str

    # What is missing and why
    missing_signal: str
    rationale: str
    kind: ProposalKind

    # Specification
    required_columns: list[str]     # must exist in the approved local schema
    formula_or_spec: str            # typed formula (derived) or spec JSON (synthetic/external)
    source_references: list[str]    # evidence_refs or research brief ids

    # Impact and risk
    expected_benefit: str
    estimated_cost: str             # "low" | "medium" | "high"
    risks: list[str]
    validation_requirements: list[str]

    # Lifecycle
    status: ProposalStatus = "pending_user_approval"
    approval_reference: str | None = None
    experiment_artifact_ref: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ---------------------------------------------------------------------------
# ExternalEnrichmentSpec
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ExternalEnrichmentSpec:
    """Deterministic, auditable specification for an allowlisted external source."""

    source_id: str          # must appear in ExternalEnrichmentRegistry allowlist
    source_version: str
    license: str
    provenance: str
    request_schema: dict[str, Any]   # deterministic, no dynamic keys
    join_keys: list[str]             # approved non-sensitive local columns
    expected_columns: list[str]
    expected_types: dict[str, str]
    freshness_policy: str            # "latest" | "pinned:{hash}"
    leakage_check_passed: bool
    privacy_check_passed: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ---------------------------------------------------------------------------
# FeatureExperimentResult
# ---------------------------------------------------------------------------

@dataclass
class FeatureExperimentResult:
    """Immutable OOF comparison result produced after an approved proposal runs."""

    result_id: str
    manifest_fingerprint: str   # benchmark manifest id
    proposal_fingerprint: str   # proposal_id
    fold_implementation_details: list[str]

    # Coverage
    oof_fold_count: int
    oof_coverage_complete: bool     # True if all folds produced predictions

    # Metrics
    balanced_accuracy: float
    raw_accuracy: float
    macro_f1: float
    fold_variance: float
    confidence_interval_95: tuple[float, float]
    failed_fold_count: int
    failure_status: str | None  # None = success; otherwise error category

    # Comparison
    baseline_balanced_accuracy: float
    baseline_raw_accuracy: float
    baseline_macro_f1: float

    # Decision
    promotion_recommended: bool
    promotion_rationale: str

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["confidence_interval_95"] = list(self.confidence_interval_95)
        return d


# ---------------------------------------------------------------------------
# ContextPacket builder
# ---------------------------------------------------------------------------

def build_context_packet(
    *,
    df_columns: list[str],
    df_dtypes: dict[str, str],
    n_rows: int,
    target_col: str,
    task_type: str,
    profile: dict[str, Any],
    prior_attempts: list[dict[str, Any]] | None = None,
    uploaded_doc_summaries: list[str] | None = None,
    source_bytes: dict[str, bytes] | None = None,
    sherlock_deduction: dict[str, Any] | None = None,
) -> ContextPacket:
    """Build a redacted ContextPacket from local facts.

    No raw rows, target values, file paths, or credentials are included.
    """
    prior_attempts = prior_attempts or []
    uploaded_doc_summaries = uploaded_doc_summaries or []
    source_bytes = source_bytes or {}
    sherlock_deduction = sherlock_deduction or {}

    # Row / column buckets
    row_bucket = (
        "tiny" if n_rows < 500
        else "small" if n_rows < 5_000
        else "medium" if n_rows < 50_000
        else "large"
    )
    control_cols = {"_row_id", "_exclude_from_oof", "_sample_weight", target_col}
    n_feature_cols = max(0, len([c for c in df_columns if c not in control_cols]))
    column_bucket = (
        "narrow" if n_feature_cols < 15
        else "moderate" if n_feature_cols < 60
        else "wide"
    )

    # Missing bucket
    missing_frac = float(profile.get("missing_ratio", 0.0))
    missing_bucket = (
        "none" if missing_frac == 0
        else "low" if missing_frac < 0.05
        else "moderate" if missing_frac < 0.20
        else "high"
    )

    # Anonymous columns (no raw control columns, no target)
    anonymous_columns: list[dict[str, Any]] = []
    for idx, col in enumerate(c for c in df_columns if c not in control_cols):
        dtype_str = str(df_dtypes.get(col, "object"))
        is_numeric = dtype_str.startswith(("int", "float", "uint", "Int", "Float"))
        cardinality = int(profile.get("column_cardinalities", {}).get(col, 0))
        miss_frac = float(profile.get("column_missing", {}).get(col, 0.0))
        anonymous_columns.append({
            "id": f"c{idx + 1}",
            "name": str(col),
            "dtype": "numeric" if is_numeric else "categorical",
            "cardinality_bucket": "low" if cardinality <= 10 else "medium" if cardinality <= 100 else "high",
            "missingness_bucket": "none" if miss_frac == 0 else "low" if miss_frac < 0.1 else "high",
        })

    numeric_count = sum(1 for c in anonymous_columns if c["dtype"] == "numeric")
    categorical_count = sum(1 for c in anonymous_columns if c["dtype"] == "categorical")

    # Class support
    class_counts = profile.get("class_counts", {})
    if task_type != "regression" and class_counts:
        n_classes = len(class_counts)
        min_support = min(class_counts.values()) if class_counts else 0
        class_support = {
            "classes": "binary" if n_classes == 2 else "multiclass",
            "minority": "lt_50" if min_support < 50 else "gte_50",
        }
    else:
        class_support = {"classes": "regression", "minority": "N/A"}

    # Preserve only the fact that source content required redaction.  The raw
    # value itself must never enter the packet, but the downstream evidence
    # boundary needs this audited signal to fail closed.
    redacted_source_content_detected = _contains_forbidden(
        [
            sherlock_deduction.get("domain_hypotheses", []),
            sherlock_deduction.get("units_detected", []),
            sherlock_deduction.get("entities_detected", []),
            sherlock_deduction.get("document_constraints", []),
            sherlock_deduction.get("prior_observations", []),
            sherlock_deduction.get("parser_warnings", []),
            sherlock_deduction.get("unsupported_format_warnings", []),
            uploaded_doc_summaries,
        ]
    )

    # Domain hypotheses from Sherlock
    raw_hypotheses = sherlock_deduction.get("domain_hypotheses", []) or []
    domain_hypotheses = [_redact(str(h)) for h in raw_hypotheses[:10]]
    units_detected = [_redact(str(u)) for u in sherlock_deduction.get("units_detected", []) or []]
    entities_detected = [_redact(str(e)) for e in sherlock_deduction.get("entities_detected", []) or []]

    # Document summaries (redact any forbidden content)
    doc_summaries = [_redact(str(s)[:600]) for s in uploaded_doc_summaries[:10]]

    # Prior attempts
    prior_count = len(prior_attempts)
    prior_best = max((float(a.get("score", 0.0)) for a in prior_attempts), default=0.0)
    strategies_tried: list[str] = []
    for attempt in prior_attempts:
        if not (attempt.get("strategy") or attempt.get("model")):
            continue
        strategy = str(attempt.get("strategy", attempt.get("model", "unknown")))
        if strategy not in strategies_tried:
            strategies_tried.append(strategy)

    # Constraints and observations from docs
    doc_constraints = [
        _redact(str(c)[:300])
        for c in sherlock_deduction.get("document_constraints", []) or []
    ]
    prior_observations = [
        _redact(str(o)[:300])
        for o in sherlock_deduction.get("prior_observations", []) or []
    ]

    # Source hashes (never include raw content)
    source_hashes = {name: _hash_source(data) for name, data in source_bytes.items()}

    packet = ContextPacket(
        packet_id=f"cp_{uuid.uuid4().hex[:12]}",
        source_hashes=source_hashes,
        task_type=task_type,
        row_bucket=row_bucket,
        column_bucket=column_bucket,
        numeric_count=numeric_count,
        categorical_count=categorical_count,
        missing_bucket=missing_bucket,
        class_support_buckets=class_support,
        anonymous_columns=anonymous_columns,
        domain_hypotheses=domain_hypotheses,
        units_detected=units_detected,
        entities_detected=entities_detected,
        document_summaries=doc_summaries,
        prior_attempt_count=prior_count,
        prior_best_metric=prior_best,
        prior_strategies_tried=strategies_tried[:20],
        document_constraints=doc_constraints,
        prior_observations=prior_observations,
        relevance_decision=str(sherlock_deduction.get("relevance_decision", "uncertain")),
        confidence=float(sherlock_deduction.get("confidence", 0.5)),
        redaction_applied=True,
        parser_warnings=list(sherlock_deduction.get("parser_warnings", []) or []),
        unsupported_format_warnings=list(sherlock_deduction.get("unsupported_format_warnings", []) or []),
        redacted_source_content_detected=redacted_source_content_detected,
    )

    # Always audit before returning
    ContextPacketAuditor().audit(packet)
    return packet


# ---------------------------------------------------------------------------
# ContextPacketAuditor
# ---------------------------------------------------------------------------

class ContextPacketAuditor:
    """Verifies a ContextPacket contains no forbidden content.

    Raises ValueError if any violation is detected.
    """

    def audit(
        self,
        packet: ContextPacket,
        *,
        requests: Sequence[Any] = (),
        extra_content: Sequence[Any] = (),
    ) -> "ContextPacketAuditResult":
        """Audit a packet and the ordered inputs proposed for its bundle.

        Requests are inspected only to derive protected-denied records; their
        values are never returned.  Candidate content, unlike requests, is a
        potential prompt source and is rejected if contaminated.
        """
        serialised = json.dumps(packet.to_dict(), default=str)
        match = _FORBIDDEN_PATTERNS.search(serialised)
        if match:
            raise ValueError(
                f"ContextPacket audit FAILED: forbidden pattern '{match.group()}' "
                f"found at position {match.start()}. "
                "The packet must not contain raw rows, paths, credentials, holdout references, "
                "or unique identifiers."
            )
        # Additional structural checks
        for col in packet.anonymous_columns:
            if not str(col.get("id", "")).startswith("c"):
                raise ValueError(
                    f"ContextPacket audit FAILED: anonymous column id '{col.get('id')}' "
                    "does not follow the 'cN' anonymous naming convention."
                )
        if any(_contains_forbidden(item) for item in extra_content):
            raise ValueError("ContextPacket audit FAILED: forbidden pattern in evidence candidate.")
        denied_request_indexes = tuple(
            index for index, request in enumerate(requests)
            if _contains_forbidden(request)
        )
        return ContextPacketAuditResult(
            protected_fields_present=(
                packet.redacted_source_content_detected or bool(denied_request_indexes)
            ),
            denied_request_indexes=denied_request_indexes,
            contaminated_source_content=packet.redacted_source_content_detected,
        )


@dataclass(frozen=True)
class ContextPacketAuditResult:
    """Derived visibility state shared by ContextPacket and bundle auditing."""

    protected_fields_present: bool
    denied_request_indexes: tuple[int, ...]
    contaminated_source_content: bool


_MAX_TRACE = 40
_MAX_MISSING = 25
_MAX_CONTRADICTIONS = 15
_MAX_ARTIFACTS = 10
_MAX_TRIAL_TABLES = 4
_MAX_CONSTRAINTS = 4
_MAX_PROMPT_CHARS = 8000


def _bounded_records(
    records: list[dict[str, Any]], *, limit: int, reason: str
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """Keep stable input order and represent a bulk exclusion compactly."""
    included = records[:limit]
    excluded = records[limit:]
    if not excluded:
        return included, None
    return included, {
        "reason": reason,
        "count": len(excluded),
        "digest": _digest(excluded),
    }


def build_evidence_bundle(
    *,
    packet: ContextPacket,
    stage: str,
    study_digest: str,
    parent_decision_id: str | None = None,
    requests: Iterable[Any] = (),
    candidates: Iterable[Any] = (),
    prior_state: dict[str, Any] | None = None,
) -> EvidenceBundle:
    """Create the only prompt-facing evidence artifact from an audited packet.

    Ordered iterables are the selection order.  Unordered collections are
    refused by the deterministic serialiser rather than given an incidental
    iteration order.
    """
    ordered_requests = tuple(requests)
    ordered_candidates = tuple(candidates)
    try:
        audit = ContextPacketAuditor().audit(
            packet, requests=ordered_requests, extra_content=ordered_candidates
        )
    except ValueError as exc:
        raise EvidenceAuditFailed(str(exc)) from exc
    if audit.contaminated_source_content:
        raise EvidenceAuditFailed("ContextPacket source content required redaction")

    if prior_state is None:
        current_state = {"state_id": packet.packet_id, "version": 0}
    else:
        state_id = str(prior_state.get("state_id", packet.packet_id))
        try:
            version = int(prior_state.get("version", 0))
        except (TypeError, ValueError) as exc:
            raise EvidenceAuditFailed("current state version must be an integer") from exc
        current_state = {"state_id": state_id, "version": version}

    superseded: list[dict[str, Any]] = []
    active_candidates: list[Any] = []
    for index, candidate in enumerate(ordered_candidates):
        if isinstance(candidate, dict) and (
            str(candidate.get("state_id", "")) == current_state["state_id"]
            and isinstance(candidate.get("version"), int)
            and candidate["version"] < current_state["version"]
        ):
            superseded.append({"source_id": f"candidate:{index}", "candidate": candidate})
        else:
            active_candidates.append(candidate)

    available_artifacts: list[dict[str, Any]] = []
    for index, hypothesis in enumerate(packet.domain_hypotheses):
        available_artifacts.append({
            "source_id": f"packet:domain_hypothesis:{index}",
            "kind": "domain_hypothesis",
            "content": hypothesis,
        })
    for index, summary in enumerate(packet.document_summaries):
        available_artifacts.append({
            "source_id": f"packet:document_summary:{index}",
            "kind": "document_summary",
            "content": summary,
        })
    for index, observation in enumerate(packet.prior_observations):
        available_artifacts.append({
            "source_id": f"packet:prior_observation:{index}",
            "kind": "prior_observation",
            "content": observation,
        })
    for index, candidate in enumerate(active_candidates):
        available_artifacts.append({
            "source_id": f"candidate:{index}",
            "kind": "candidate",
            "content": candidate,
        })
    artifacts, artifact_exclusion = _bounded_records(
        available_artifacts, limit=_MAX_ARTIFACTS, reason="artifact-cap"
    )

    available_trials = [
        {"source_id": f"packet:trial:{index}", "strategy": strategy}
        for index, strategy in enumerate(packet.prior_strategies_tried)
    ]
    trial_tables, trial_exclusion = _bounded_records(
        available_trials, limit=_MAX_TRIAL_TABLES, reason="trial-table-cap"
    )
    constraint_records = [
        {"source_id": f"packet:constraint:{index}", "content": constraint}
        for index, constraint in enumerate(packet.document_constraints)
    ]
    selected_constraints, constraint_exclusion = _bounded_records(
        constraint_records, limit=_MAX_CONSTRAINTS, reason="constraint-cap"
    )
    known_constraints = [record["content"] for record in selected_constraints]

    values_by_key: dict[str, list[tuple[int, str, Any]]] = {}
    for index, candidate in enumerate(active_candidates):
        if not isinstance(candidate, dict) or "key" not in candidate or "value" not in candidate:
            continue
        key = str(candidate["key"])
        values_by_key.setdefault(key, []).append((index, str(candidate.get("source", "candidate")), candidate["value"]))
    contradictions: list[dict[str, Any]] = []
    for key in sorted(values_by_key):
        values = values_by_key[key]
        distinct_values = {_canonical_json(value) for _, _, value in values}
        if len(distinct_values) > 1:
            contradictions.append({
                "key": key,
                "sources": [source for _, source, _ in values],
                "values": [value for _, _, value in values],
            })
    contradictions, contradiction_exclusion = _bounded_records(
        contradictions, limit=_MAX_CONTRADICTIONS, reason="contradiction-cap"
    )

    missing_evidence: list[dict[str, Any]] = []
    denied_indexes = set(audit.denied_request_indexes)
    for index, _request in enumerate(ordered_requests):
        missing_evidence.append({
            "reason": "protected-denied" if index in denied_indexes else "requested-missing",
            "request_id": f"request:{index}",
        })
    missing_evidence, missing_exclusion = _bounded_records(
        missing_evidence, limit=_MAX_MISSING, reason="missing-evidence-cap"
    )

    retrieval_trace: list[dict[str, Any]] = []
    for record in artifacts + trial_tables + selected_constraints:
        retrieval_trace.append({"source_id": record["source_id"], "status": "included"})
    for contradiction in contradictions:
        retrieval_trace.append({"source_id": f"contradiction:{contradiction['key']}", "status": "included"})
    for summary in (
        artifact_exclusion,
        trial_exclusion,
        constraint_exclusion,
        contradiction_exclusion,
        missing_exclusion,
    ):
        if summary is not None:
            retrieval_trace.append(summary)
    if superseded:
        retrieval_trace.append({
            "reason": "superseded",
            "count": len(superseded),
            "digest": _digest(superseded),
        })
    if len(retrieval_trace) > _MAX_TRACE:
        raise EvidenceAuditFailed("evidence selection exceeded the retrieval trace cap")

    manifest_summary = {
        "packet_id": packet.packet_id,
        "task_type": packet.task_type,
        "row_bucket": packet.row_bucket,
        "column_bucket": packet.column_bucket,
        "numeric_count": packet.numeric_count,
        "categorical_count": packet.categorical_count,
        "missing_bucket": packet.missing_bucket,
        "class_support_buckets": {
            key: packet.class_support_buckets[key] for key in sorted(packet.class_support_buckets)
        },
        "source_hashes": {key: packet.source_hashes[key] for key in sorted(packet.source_hashes)},
    }
    bundle_payload = {
        "study_digest": study_digest,
        "stage": stage,
        "parent_decision_id": parent_decision_id,
        "manifest_summary": manifest_summary,
        "current_state": current_state,
        "artifacts": artifacts,
        "trial_tables": trial_tables,
        "known_constraints": known_constraints,
        "contradictions": contradictions,
        "missing_evidence": missing_evidence,
        "retrieval_trace": retrieval_trace,
        "protected_fields_present": audit.protected_fields_present,
    }
    return EvidenceBundle(
        bundle_id=f"eb_{_digest(bundle_payload)}",
        study_digest=study_digest,
        stage=stage,
        parent_decision_id=parent_decision_id,
        manifest_summary=manifest_summary,
        current_state=current_state,
        artifacts=artifacts,
        trial_tables=trial_tables,
        known_constraints=known_constraints,
        contradictions=contradictions,
        missing_evidence=missing_evidence,
        retrieval_trace=retrieval_trace,
        protected_fields_present=audit.protected_fields_present,
    )


def render_evidence_prompt(bundle: EvidenceBundle) -> str:
    """Render a canonical EvidenceBundle deterministically within its prompt cap."""
    if not isinstance(bundle, EvidenceBundle):
        raise TypeError("render_evidence_prompt accepts only EvidenceBundle")
    sections = [
        f"EVIDENCE BUNDLE [{bundle.bundle_id}]",
        f"Study: {bundle.study_digest} | Stage: {bundle.stage}",
        "Manifest: " + _canonical_json(bundle.manifest_summary),
        "Current state: " + _canonical_json(bundle.current_state),
        "Artifacts: " + _canonical_json(bundle.artifacts),
        "Trial tables: " + _canonical_json(bundle.trial_tables),
        "Known constraints: " + _canonical_json(bundle.known_constraints),
        "Contradictions: " + _canonical_json(bundle.contradictions),
        "Missing evidence: " + _canonical_json(bundle.missing_evidence),
        "Retrieval trace: " + _canonical_json(bundle.retrieval_trace),
        f"Protected fields present: {str(bundle.protected_fields_present).lower()}",
    ]
    return "\n".join(sections)[:_MAX_PROMPT_CHARS]
