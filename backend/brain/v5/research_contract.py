"""Typed, privacy-preserving contracts for Vixana browser research.

The browser is an evidence collector, never a planner or executor.  This module
keeps that boundary deterministic so every V5 caller shares the same gate,
redaction, lifecycle, and audit artifact.
"""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Literal

import pandas as pd


TerminalStatus = Literal["complete", "blocked", "timed_out", "failed", "skipped"]
ReasonCode = Literal[
    "unknown_semantics", "missing_representation", "domain_formula",
    "missingness_process", "feature_coverage_gap", "hpo_schema_uncertainty",
    "model_family_gap", "plateau", "fold_instability", "candidate_disagreement",
    "unsupported_capability", "external_standard",
]

VALID_REASON_CODES = frozenset(ReasonCode.__args__)
_FORBIDDEN_TEXT = re.compile(r"(?:/home/|\\\\|\.csv\b|api[_ -]?key|token|password|secret|holdout)", re.I)


@dataclass(frozen=True)
class RedactedSchemaProfile:
    """Development-only aggregate facts with stable anonymous column ids."""

    task_type: str
    row_count: int
    column_count: int
    class_support_buckets: dict[str, str]
    columns: list[dict[str, Any]]
    installed_models: list[str]
    hpo_schema: dict[str, list[str]]


@dataclass(frozen=True)
class ResearchRequest:
    request_id: str
    run_id: str
    manifest_id: str
    requester_stage: str
    requester_agent: str
    reason_code: str
    question: str
    decision_to_change: str
    evidence_refs: list[str]
    schema_profile: RedactedSchemaProfile
    blocking: bool = True
    timeout_seconds: int = 35
    max_sources: int = 5
    allowed_scope: tuple[str, ...] = ("official estimator docs", "official API reference", "primary research")
    prohibited_actions: tuple[str, ...] = ("login", "upload", "download", "install", "submit forms")

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["schema_profile"] = asdict(self.schema_profile)
        return payload


@dataclass
class ResearchBrief:
    request_id: str
    status: TerminalStatus
    provider_status: str
    question: str
    sources: list[dict[str, Any]] = field(default_factory=list)
    findings: list[dict[str, Any]] = field(default_factory=list)
    feature_suggestions: list[dict[str, Any]] = field(default_factory=list)
    hpo_recommendations: list[dict[str, Any]] = field(default_factory=list)
    capability_proposals: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    events: list[dict[str, Any]] = field(default_factory=list)
    current_url: str = ""
    screenshot_path: str = ""
    page_excerpt: str = ""
    source_excerpts: list[dict[str, str]] = field(default_factory=list)
    hpo_review: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def build_redacted_schema_profile(df: pd.DataFrame, target_col: str, task_type: str) -> RedactedSchemaProfile:
    """Return only buckets and anonymous column identifiers; never labels/rows."""
    from backend.brain.v5.hpo_spaces import HPO_SPACES

    columns: list[dict[str, Any]] = []
    for index, name in enumerate(col for col in df.columns if col not in {target_col, "_row_id", "_exclude_from_oof", "_sample_weight"}):
        series = df[name]
        non_null = series.dropna()
        cardinality = non_null.nunique(dropna=True)
        columns.append({
            "id": f"c{index + 1}",
            "dtype": "numeric" if pd.api.types.is_numeric_dtype(series) else "categorical",
            "role": "numeric" if pd.api.types.is_numeric_dtype(series) else "categorical",
            "cardinality_bucket": "low" if cardinality <= 10 else "medium" if cardinality <= 100 else "high",
            "missingness_bucket": "none" if series.isna().mean() == 0 else "low" if series.isna().mean() < .1 else "high",
        })
    counts = df[target_col].value_counts(dropna=True)
    support = {"classes": "binary" if len(counts) == 2 else "multiclass", "minority": "lt_50" if (counts.min() if len(counts) else 0) < 50 else "gte_50"}
    return RedactedSchemaProfile(
        task_type=task_type,
        row_count=len(df),
        column_count=len(columns),
        class_support_buckets=support,
        columns=columns,
        installed_models=sorted(HPO_SPACES),
        hpo_schema={model: sorted(space) for model, space in HPO_SPACES.items()},
    )


class ResearchGate:
    """Pure request validation; web data cannot bypass this gate."""

    def __init__(self, enabled: bool = True, max_requests: int = 25) -> None:
        self.enabled = enabled
        self.max_requests = max_requests

    def validate(self, request: ResearchRequest, requests_used: int) -> tuple[bool, str]:
        from backend.brain.v5.context_packet import ELIGIBLE_RESEARCH_AGENTS

        if not self.enabled:
            return False, "browser_research_disabled"
        if request.requester_agent not in ELIGIBLE_RESEARCH_AGENTS:
            return False, f"agent_not_in_research_allowlist:{request.requester_agent}"
        if request.reason_code not in VALID_REASON_CODES:
            return False, "unknown_reason_code"
        if len(request.question.strip()) < 18 or len(request.question) > 300:
            return False, "question_not_bounded"
        if not request.decision_to_change.strip() or not request.evidence_refs:
            return False, "missing_decision_or_evidence"
        if requests_used >= self.max_requests:
            return False, "browser_budget_exhausted"
        serialized = json.dumps(request.to_dict(), sort_keys=True)
        if _FORBIDDEN_TEXT.search(serialized):
            return False, "privacy_or_holdout_violation"
        return True, "approved"


class ResearchBroker:
    """Synchronously coordinates one bounded decision without a service rewrite."""

    def __init__(self, run_dir: str, run_id: str, manifest_id: str, *, enabled: bool = True,
                 event_callback: Callable[[dict[str, Any]], None] | None = None,
                 provider: Any | None = None, max_requests: int = 25) -> None:
        self.run_dir = Path(run_dir)
        self.run_id = run_id
        self.manifest_id = manifest_id
        self.gate = ResearchGate(enabled=enabled, max_requests=max_requests)
        self.event_callback = event_callback
        self.provider = provider
        self._cache: dict[str, ResearchBrief] = {}
        self._requests_used = 0


    def create_request(self, *, requester_stage: str, requester_agent: str, reason_code: str,
                       question: str, decision_to_change: str, evidence_refs: list[str],
                       df: pd.DataFrame, target_col: str, task_type: str, blocking: bool = True) -> ResearchRequest:
        return ResearchRequest(
            request_id=f"rr_{uuid.uuid4().hex}", run_id=self.run_id, manifest_id=self.manifest_id,
            requester_stage=requester_stage, requester_agent=requester_agent, reason_code=reason_code.strip(),
            question=question.strip(), decision_to_change=decision_to_change.strip(), evidence_refs=list(evidence_refs),
            schema_profile=build_redacted_schema_profile(df, target_col, task_type), blocking=blocking,
        )



    def request(self, request: ResearchRequest) -> ResearchBrief:
        key = hashlib.sha256(f"{request.manifest_id}|{request.reason_code}|{request.question.lower().strip()}".encode()).hexdigest()
        if key in self._cache:
            return self._cache[key]
        approved, reason = self.gate.validate(request, self._requests_used)
        if not approved:
            brief = ResearchBrief(request.request_id, "skipped", reason, request.question, warnings=[reason])
            brief.hpo_review = {"mode": "fallback_local_schema", "outcome": "not_reviewed", "items": []}
            self._publish("research_fallback", request, brief, state="fallback_local_schema")
            self._persist(request, brief)
            self._cache[key] = brief
            return brief

        self._requests_used += 1
        self._publish("research_requested", request, None, state="research_requested")
        self._publish("research_queued", request, None, state="waiting_for_browser_research")
        if self.provider is None:
            from backend.brain.v5.browser_use_research_provider import BrowserResearchConfig, BrowserUseResearchProvider
            provider_config = BrowserResearchConfig.from_env()
            # The immutable V5 run configuration controls whether a validated
            # request may browse.  Environment variables still tune timeout,
            # domains, and source limits, but cannot silently disable a run
            # whose broker was explicitly enabled.
            if self.gate.enabled and not provider_config.enabled:
                provider_config = replace(provider_config, enabled=True)
            self.provider = BrowserUseResearchProvider(provider_config)

        def on_provider_event(event: dict[str, Any]) -> None:
            event_payload = dict(event)
            event_name = str(event_payload.pop("event", "research_started"))
            self._publish(event_name, request, None, **event_payload)

        result = self.provider.research(request.question, event_callback=on_provider_event, artifact_dir=self.run_dir)
        status_map = {"ok": "complete", "timeout": "timed_out", "disabled": "skipped"}
        terminal: TerminalStatus = status_map.get(str(result.get("status")), "blocked" if str(result.get("status", "")).startswith(("blocked", "prompt_")) else "failed")
        brief = ResearchBrief(
            request_id=request.request_id, status=terminal, provider_status=str(result.get("status", "provider_error")),
            question=request.question, sources=list(result.get("sources", [])), warnings=list(result.get("warnings", [])),
            events=list(result.get("events", [])), current_url=str(result.get("current_url", "")),
            screenshot_path=str(result.get("screenshot_path", "")),
            page_excerpt=str(result.get("page_excerpt", ""))[:3000],
            source_excerpts=[
                {"url": str(item.get("url", "")), "excerpt": str(item.get("excerpt", ""))[:800]}
                for item in result.get("source_excerpts", []) if isinstance(item, dict)
            ],
        )
        brief.hpo_review = review_hpo_recommendations(brief, request.schema_profile)
        event = "research_completed" if terminal == "complete" else f"research_{terminal}"
        self._publish(event, request, brief, state="reviewing_research" if terminal == "complete" else "fallback_local_schema")
        self._publish("hpo_review_completed", request, brief, state=brief.hpo_review["mode"])
        self._persist(request, brief)
        self._cache[key] = brief
        return brief

    def _publish(self, event: str, request: ResearchRequest, brief: ResearchBrief | None, **extra: Any) -> None:
        payload: dict[str, Any] = {
            "event": event, "request_id": request.request_id, "requester": {"stage": request.requester_stage, "agent": request.requester_agent},
            "decision": request.decision_to_change, "question": request.question, "query": request.question,
            "status": extra.pop("state", "browsing"), "events": (brief.events if brief else []), **extra,
        }
        if brief:
            payload.update(brief.to_dict())
            payload["event"] = event
        if self.event_callback:
            self.event_callback(payload)

    def _persist(self, request: ResearchRequest, brief: ResearchBrief) -> None:
        self.run_dir.mkdir(parents=True, exist_ok=True)
        destination = self.run_dir / "cloud_research.json"
        temporary = destination.with_suffix(".tmp")
        temporary.write_text(json.dumps({"request": request.to_dict(), "brief": brief.to_dict()}, indent=2, default=str), encoding="utf-8")
        temporary.replace(destination)


def review_hpo_recommendations(brief: ResearchBrief, profile: RedactedSchemaProfile) -> dict[str, Any]:
    """Only existing local schema parameters can be accepted as advisory evidence."""
    if brief.status != "complete":
        return {"mode": "fallback_local_schema", "outcome": "not_reviewed", "items": []}
    items: list[dict[str, Any]] = []
    for item in brief.hpo_recommendations:
        family, parameter = item.get("family"), item.get("parameter")
        valid = isinstance(family, str) and isinstance(parameter, str) and parameter in profile.hpo_schema.get(family, [])
        items.append({"family": family, "parameter": parameter, "outcome": "approved_existing_schema" if valid else "research_only"})
    return {"mode": "approved_existing_schema" if any(i["outcome"] == "approved_existing_schema" for i in items) else "research_only", "outcome": "completed", "items": items}
