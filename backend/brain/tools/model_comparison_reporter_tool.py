"""
Vixana Brain V2 Model Comparison Reporter Tool.

This module creates an honest model comparison report from privacy-safe
aggregate candidate metadata.

It does not train models.
It does not promote models.
It does not export models.
It does not mutate BestModelKeeper.

The report keeps every useful candidate visible:
- keeper best
- promotion candidates
- trained_not_promoted candidates
- skipped candidates
- failed candidates
- diagnostic-only candidates
- ensemble candidates
- HPO trial summaries
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field, is_dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

try:
    from backend.brain.messages import StageName, to_json_safe, utc_now_iso
except Exception:  # pragma: no cover
    from datetime import datetime, timezone

    class StageName(str, Enum):
        STAGE_1_DATA_REASONING = "stage_1_data_reasoning"
        STAGE_2_MODELING = "stage_2_modeling"
        STAGE_3_ADVANCED_LAB = "stage_3_advanced_lab"
        CROSS_STAGE = "cross_stage"

    def utc_now_iso() -> str:
        return datetime.now(timezone.utc).isoformat()

    def to_json_safe(value: Any) -> Any:
        if isinstance(value, Enum):
            return value.value
        if value is None or isinstance(value, (str, int, float, bool)):
            return value
        if is_dataclass(value):
            return to_json_safe(asdict(value))
        if isinstance(value, Mapping):
            return {str(k): to_json_safe(v) for k, v in value.items()}
        if isinstance(value, (list, tuple, set)):
            return [to_json_safe(v) for v in value]
        return str(value)


JsonDict = Dict[str, Any]


class CandidateStatus(str, Enum):
    KEEPER_BEST = "keeper_best"
    PROMOTION_CANDIDATE = "promotion_candidate"
    TRAINED_NOT_PROMOTED = "trained_not_promoted"
    TRAINED = "trained"
    SKIPPED = "skipped"
    FAILED = "failed"
    DIAGNOSTIC_ONLY = "diagnostic_only"
    BLOCKED = "blocked"
    UNKNOWN = "unknown"


class ReportDecision(str, Enum):
    READY = "ready"
    READY_WITH_WARNINGS = "ready_with_warnings"
    DEFER = "defer"
    BLOCKED = "blocked"


class ComparisonSeverity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    HIGH = "high"
    CRITICAL = "critical"


FORBIDDEN_CONTEXT_KEYS = {
    "raw_rows",
    "rows",
    "sample_rows",
    "samples",
    "raw_target_values",
    "target_values",
    "raw_predictions",
    "predictions",
    "validation_predictions",
    "test_predictions",
    "test_preds",
    "submission_predictions",
    "leaderboard_feedback",
    "public_lb",
    "private_lb",
    "file_path",
    "filepath",
    "path",
    "absolute_path",
    "local_path",
    "secret",
    "secrets",
    "token",
    "api_key",
    "apikey",
    "password",
    "email",
    "phone",
    "address",
    "unique_ids",
    "identifiers",
    "uuid",
    "guid",
    "raw_text",
    "free_text_payload",
}


@dataclass(frozen=True)
class CandidateComparisonRecord:
    candidate_id: str
    family: str
    status: CandidateStatus
    score: Optional[float]
    metric: str
    stage: StageName
    rank: Optional[int] = None
    greater_is_better: bool = True
    is_keeper_best: bool = False
    promoted_by_keeper: bool = False
    diagnostic_only: bool = False
    reason: str = ""
    not_promoted_reason: str = ""
    validation_strategy: str = "unknown"
    artifact_refs: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    safe_params_summary: JsonDict = field(default_factory=dict)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class ComparisonFinding:
    finding_id: str
    severity: ComparisonSeverity
    problem: str
    evidence: str
    required_action: str

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class ModelComparisonReport:
    run_id: str
    stage: StageName
    decision: ReportDecision
    reason: str
    metric: str
    greater_is_better: bool
    target_score: Optional[float]
    current_best_score: Optional[float]
    current_best_candidate_id: Optional[str]
    evaluated_candidate_count: int
    trained_candidate_count: int
    skipped_candidate_count: int
    failed_candidate_count: int
    diagnostic_candidate_count: int
    candidate_records: List[CandidateComparisonRecord]
    ranked_candidates: List[JsonDict]
    keeper_summary: JsonDict
    comparison_findings: List[ComparisonFinding]
    warnings: List[str]
    blocked_actions: List[JsonDict]
    artifacts_to_write: List[str]
    trace_events_to_write: List[str]
    keeper_safety: JsonDict
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class ModelComparisonReporterConfig:
    default_artifact_name: str = "model_comparison_report.json"
    max_param_summary_items: int = 40
    score_epsilon: float = 1e-12


def _safe_stage(value: Any) -> StageName:
    try:
        return StageName(str(value))
    except Exception:
        return StageName.STAGE_2_MODELING


def _safe_status(value: Any) -> CandidateStatus:
    text = str(value or "").strip().lower()
    aliases = {
        "best": CandidateStatus.KEEPER_BEST,
        "keeper": CandidateStatus.KEEPER_BEST,
        "keeper_best": CandidateStatus.KEEPER_BEST,
        "promoted": CandidateStatus.KEEPER_BEST,
        "promotion_candidate": CandidateStatus.PROMOTION_CANDIDATE,
        "trained_not_promoted": CandidateStatus.TRAINED_NOT_PROMOTED,
        "not_promoted": CandidateStatus.TRAINED_NOT_PROMOTED,
        "trained": CandidateStatus.TRAINED,
        "skipped": CandidateStatus.SKIPPED,
        "failed": CandidateStatus.FAILED,
        "error": CandidateStatus.FAILED,
        "diagnostic": CandidateStatus.DIAGNOSTIC_ONLY,
        "diagnostic_only": CandidateStatus.DIAGNOSTIC_ONLY,
        "blocked": CandidateStatus.BLOCKED,
    }
    return aliases.get(text, CandidateStatus.UNKNOWN)


def _safe_float_or_none(value: Any) -> Optional[float]:
    try:
        if value is None:
            return None
        return float(value)
    except Exception:
        return None


def _safe_int_or_none(value: Any) -> Optional[int]:
    try:
        if value is None:
            return None
        return int(value)
    except Exception:
        return None


def _safe_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes", "y"}
    if value is None:
        return default
    return bool(value)


def _as_str_list(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return [str(x) for x in value]
    return [str(value)]


def metric_greater_is_better(metric: str) -> bool:
    text = metric.lower().strip()
    lower_is_better_markers = [
        "loss",
        "logloss",
        "log_loss",
        "rmse",
        "mse",
        "mae",
        "error",
        "rmsle",
        "mape",
    ]
    return not any(marker in text for marker in lower_is_better_markers)


def score_is_better(
    candidate_score: Optional[float],
    reference_score: Optional[float],
    *,
    greater_is_better: bool,
    epsilon: float,
) -> bool:
    if candidate_score is None or reference_score is None:
        return False
    if greater_is_better:
        return candidate_score > reference_score + epsilon
    return candidate_score < reference_score - epsilon


def find_forbidden_context_keys(payload: Any) -> List[str]:
    found: List[str] = []

    def walk(obj: Any, prefix: str = "") -> None:
        if isinstance(obj, Mapping):
            for key, value in obj.items():
                key_str = str(key)
                key_norm = key_str.lower().strip()
                full_path = f"{prefix}.{key_str}" if prefix else key_str
                if key_norm in FORBIDDEN_CONTEXT_KEYS:
                    found.append(full_path)
                walk(value, full_path)
        elif isinstance(obj, (list, tuple)):
            for idx, item in enumerate(obj):
                walk(item, f"{prefix}[{idx}]")

    walk(payload)
    return found


def validate_privacy_safe_context(context: Mapping[str, Any]) -> None:
    forbidden = find_forbidden_context_keys(context)
    if forbidden:
        raise ValueError(
            "ModelComparisonReporterTool received forbidden privacy-sensitive key(s): "
            + ", ".join(forbidden)
        )


def sanitize_params_summary(
    value: Any,
    *,
    max_items: int,
) -> JsonDict:
    if not isinstance(value, Mapping):
        return {}

    forbidden_param_keys = {
        "path",
        "file_path",
        "filepath",
        "token",
        "secret",
        "password",
        "api_key",
        "email",
        "phone",
        "address",
    }

    safe: JsonDict = {}
    for key, item in value.items():
        if len(safe) >= max_items:
            break

        key_str = str(key)
        if key_str.lower().strip() in forbidden_param_keys:
            continue

        if isinstance(item, (str, int, float, bool)) or item is None:
            safe[key_str] = item
        elif isinstance(item, (list, tuple)):
            safe[key_str] = [str(x) for x in item[:10]]
        else:
            safe[key_str] = str(item)

    return safe


def parse_candidate_records(
    context: Mapping[str, Any],
    *,
    default_stage: StageName,
    default_metric: str,
    greater_is_better: bool,
    config: ModelComparisonReporterConfig,
) -> List[CandidateComparisonRecord]:
    raw = context.get("candidate_records", context.get("candidate_summaries", context.get("candidates", []))) or []
    if not isinstance(raw, list):
        return []

    records: List[CandidateComparisonRecord] = []

    for item in raw:
        if not isinstance(item, Mapping):
            continue

        candidate_id = str(item.get("candidate_id", item.get("id", ""))).strip()
        if not candidate_id:
            continue

        status = _safe_status(item.get("status", "unknown"))
        is_keeper_best = _safe_bool(item.get("is_keeper_best", False)) or status == CandidateStatus.KEEPER_BEST
        promoted_by_keeper = _safe_bool(item.get("promoted_by_keeper", False)) or is_keeper_best
        diagnostic_only = _safe_bool(item.get("diagnostic_only", False)) or status == CandidateStatus.DIAGNOSTIC_ONLY

        records.append(
            CandidateComparisonRecord(
                candidate_id=candidate_id,
                family=str(item.get("family", item.get("model_family", "unknown"))),
                status=status,
                score=_safe_float_or_none(item.get("score", item.get("validation_score"))),
                metric=str(item.get("metric", default_metric)),
                stage=_safe_stage(item.get("stage", default_stage.value)),
                rank=_safe_int_or_none(item.get("rank")),
                greater_is_better=_safe_bool(item.get("greater_is_better", greater_is_better), greater_is_better),
                is_keeper_best=is_keeper_best,
                promoted_by_keeper=promoted_by_keeper,
                diagnostic_only=diagnostic_only,
                reason=str(item.get("reason", "")),
                not_promoted_reason=str(item.get("not_promoted_reason", "")),
                validation_strategy=str(item.get("validation_strategy", context.get("validation_strategy", "unknown"))),
                artifact_refs=_as_str_list(item.get("artifact_refs", item.get("artifacts", []))),
                warnings=_as_str_list(item.get("warnings")),
                safe_params_summary=sanitize_params_summary(
                    item.get("params_summary", item.get("params", {})),
                    max_items=config.max_param_summary_items,
                ),
            )
        )

    return records


def rank_candidate_records(
    records: List[CandidateComparisonRecord],
    *,
    greater_is_better: bool,
) -> List[JsonDict]:
    scorable = [record for record in records if record.score is not None]
    sorted_records = sorted(
        scorable,
        key=lambda record: float(record.score if record.score is not None else 0.0),
        reverse=greater_is_better,
    )

    ranked: List[JsonDict] = []
    for idx, record in enumerate(sorted_records, start=1):
        ranked.append(
            {
                "rank": idx,
                "candidate_id": record.candidate_id,
                "family": record.family,
                "score": record.score,
                "metric": record.metric,
                "status": record.status.value,
                "is_keeper_best": record.is_keeper_best,
                "promoted_by_keeper": record.promoted_by_keeper,
                "diagnostic_only": record.diagnostic_only,
            }
        )

    return ranked


class ModelComparisonReporterTool:
    """Build an honest candidate comparison report."""

    tool_name = "ModelComparisonReporterTool"

    def __init__(self, config: Optional[ModelComparisonReporterConfig] = None) -> None:
        self.config = config or ModelComparisonReporterConfig()

    def decide(self, context: Mapping[str, Any]) -> ModelComparisonReport:
        validate_privacy_safe_context(context)

        run_id = str(context.get("run_id", "unknown_run"))
        stage = _safe_stage(context.get("stage", StageName.STAGE_2_MODELING.value))
        metric = str(context.get("metric", "unknown"))
        greater_is_better = _safe_bool(
            context.get("greater_is_better", metric_greater_is_better(metric)),
            metric_greater_is_better(metric),
        )
        target_score = _safe_float_or_none(context.get("target_score"))
        current_best_score = _safe_float_or_none(context.get("current_best_score"))
        current_best_candidate_id = (
            str(context.get("current_best_candidate_id"))
            if context.get("current_best_candidate_id") is not None
            else None
        )

        records = parse_candidate_records(
            context,
            default_stage=stage,
            default_metric=metric,
            greater_is_better=greater_is_better,
            config=self.config,
        )

        if not records:
            return self._defer(
                run_id=run_id,
                stage=stage,
                metric=metric,
                greater_is_better=greater_is_better,
                target_score=target_score,
                current_best_score=current_best_score,
                current_best_candidate_id=current_best_candidate_id,
                reason="No candidate records were provided.",
                warning="Model comparison requires at least one candidate summary.",
            )

        findings = self._find_comparison_issues(
            records=records,
            current_best_score=current_best_score,
            current_best_candidate_id=current_best_candidate_id,
            greater_is_better=greater_is_better,
        )

        warnings = sorted({finding.problem for finding in findings if finding.severity != ComparisonSeverity.INFO})

        decision = ReportDecision.READY
        reason = "Model comparison report created."

        if any(f.severity == ComparisonSeverity.CRITICAL for f in findings):
            decision = ReportDecision.READY_WITH_WARNINGS
            reason = "Model comparison report created with critical consistency warnings."
        elif warnings:
            decision = ReportDecision.READY_WITH_WARNINGS
            reason = "Model comparison report created with warnings."

        trained_statuses = {
            CandidateStatus.KEEPER_BEST,
            CandidateStatus.PROMOTION_CANDIDATE,
            CandidateStatus.TRAINED_NOT_PROMOTED,
            CandidateStatus.TRAINED,
        }

        ranked = rank_candidate_records(records, greater_is_better=greater_is_better)

        return ModelComparisonReport(
            run_id=run_id,
            stage=stage,
            decision=decision,
            reason=reason,
            metric=metric,
            greater_is_better=greater_is_better,
            target_score=target_score,
            current_best_score=current_best_score,
            current_best_candidate_id=current_best_candidate_id,
            evaluated_candidate_count=len(records),
            trained_candidate_count=sum(1 for r in records if r.status in trained_statuses),
            skipped_candidate_count=sum(1 for r in records if r.status == CandidateStatus.SKIPPED),
            failed_candidate_count=sum(1 for r in records if r.status == CandidateStatus.FAILED),
            diagnostic_candidate_count=sum(1 for r in records if r.diagnostic_only or r.status == CandidateStatus.DIAGNOSTIC_ONLY),
            candidate_records=records,
            ranked_candidates=ranked,
            keeper_summary=self._keeper_summary(
                records=records,
                current_best_score=current_best_score,
                current_best_candidate_id=current_best_candidate_id,
                greater_is_better=greater_is_better,
            ),
            comparison_findings=findings,
            warnings=warnings,
            blocked_actions=self._blocked_actions(),
            artifacts_to_write=[self.config.default_artifact_name],
            trace_events_to_write=[
                "model_comparison_started",
                "candidate_records_loaded",
                "candidate_records_ranked",
                "keeper_consistency_checked",
                "not_promoted_reasons_checked",
                "model_comparison_report_written",
                "model_comparison_completed",
            ],
            keeper_safety=self._keeper_safety(),
        )

    def save_report(self, report: ModelComparisonReport, output_dir: str | Path) -> Path:
        output_path = Path(output_dir) / self.config.default_artifact_name
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(report.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return output_path

    def decide_and_save(self, context: Mapping[str, Any], output_dir: str | Path) -> ModelComparisonReport:
        report = self.decide(context)
        self.save_report(report, output_dir)
        return report

    def _find_comparison_issues(
        self,
        *,
        records: List[CandidateComparisonRecord],
        current_best_score: Optional[float],
        current_best_candidate_id: Optional[str],
        greater_is_better: bool,
    ) -> List[ComparisonFinding]:
        findings: List[ComparisonFinding] = []

        keeper_records = [r for r in records if r.is_keeper_best or r.status == CandidateStatus.KEEPER_BEST]

        if current_best_candidate_id and not any(r.candidate_id == current_best_candidate_id for r in records):
            findings.append(
                ComparisonFinding(
                    finding_id="comparison_finding_001",
                    severity=ComparisonSeverity.HIGH,
                    problem="Current keeper candidate ID is not present in candidate records.",
                    evidence=f"current_best_candidate_id={current_best_candidate_id}",
                    required_action="Add keeper candidate record or audit BestModelKeeper handoff.",
                )
            )

        if len(keeper_records) > 1:
            findings.append(
                ComparisonFinding(
                    finding_id="comparison_finding_002",
                    severity=ComparisonSeverity.HIGH,
                    problem="Multiple candidates are marked as keeper_best.",
                    evidence="More than one keeper_best marker found.",
                    required_action="Only BestModelKeeper should mark one current best candidate.",
                )
            )

        for record in records:
            if record.status == CandidateStatus.TRAINED_NOT_PROMOTED and not record.not_promoted_reason:
                findings.append(
                    ComparisonFinding(
                        finding_id=f"missing_not_promoted_reason_{record.candidate_id}",
                        severity=ComparisonSeverity.WARNING,
                        problem="Trained-not-promoted candidate is missing a reason.",
                        evidence=f"candidate_id={record.candidate_id}",
                        required_action="Add reason such as lower score, diagnostic-only, failed validation, or keeper tie.",
                    )
                )

            if record.diagnostic_only and record.promoted_by_keeper:
                findings.append(
                    ComparisonFinding(
                        finding_id=f"diagnostic_promoted_{record.candidate_id}",
                        severity=ComparisonSeverity.CRITICAL,
                        problem="Diagnostic-only candidate is marked as promoted.",
                        evidence=f"candidate_id={record.candidate_id}",
                        required_action="Diagnostic-only candidates must never be promoted.",
                    )
                )

            if record.promoted_by_keeper and current_best_score is not None:
                if record.score is not None:
                    if abs(record.score - current_best_score) > self.config.score_epsilon:
                        findings.append(
                            ComparisonFinding(
                                finding_id=f"promoted_score_mismatch_{record.candidate_id}",
                                severity=ComparisonSeverity.HIGH,
                                problem="Promoted candidate score differs from current_best_score.",
                                evidence=f"candidate_score={record.score}, current_best_score={current_best_score}",
                                required_action="Audit BestModelKeeper score source.",
                            )
                        )

        scorable = [r for r in records if r.score is not None and not r.diagnostic_only]
        if current_best_score is not None:
            for record in scorable:
                if score_is_better(
                    record.score,
                    current_best_score,
                    greater_is_better=greater_is_better,
                    epsilon=self.config.score_epsilon,
                ) and not record.promoted_by_keeper:
                    findings.append(
                        ComparisonFinding(
                            finding_id=f"candidate_better_than_keeper_{record.candidate_id}",
                            severity=ComparisonSeverity.HIGH,
                            problem="A non-promoted candidate appears better than current_best_score.",
                            evidence=f"candidate_id={record.candidate_id}, score={record.score}, keeper_score={current_best_score}",
                            required_action="Submit candidate to BestModelKeeper or audit metric direction.",
                        )
                    )

        for record in records:
            if record.status == CandidateStatus.SKIPPED and not record.reason:
                findings.append(
                    ComparisonFinding(
                        finding_id=f"skipped_missing_reason_{record.candidate_id}",
                        severity=ComparisonSeverity.WARNING,
                        problem="Skipped candidate is missing skip reason.",
                        evidence=f"candidate_id={record.candidate_id}",
                        required_action="Record dependency missing, budget skipped, invalid combo, or unsupported data type.",
                    )
                )

            if record.status == CandidateStatus.FAILED and not record.reason:
                findings.append(
                    ComparisonFinding(
                        finding_id=f"failed_missing_reason_{record.candidate_id}",
                        severity=ComparisonSeverity.WARNING,
                        problem="Failed candidate is missing failure reason.",
                        evidence=f"candidate_id={record.candidate_id}",
                        required_action="Record concise failure reason without private traceback paths.",
                    )
                )

        return findings

    def _keeper_summary(
        self,
        *,
        records: List[CandidateComparisonRecord],
        current_best_score: Optional[float],
        current_best_candidate_id: Optional[str],
        greater_is_better: bool,
    ) -> JsonDict:
        keeper_record = None
        if current_best_candidate_id:
            for record in records:
                if record.candidate_id == current_best_candidate_id:
                    keeper_record = record
                    break

        if keeper_record is None:
            for record in records:
                if record.is_keeper_best:
                    keeper_record = record
                    break

        best_scorable = None
        scorable = [r for r in records if r.score is not None and not r.diagnostic_only]
        if scorable:
            best_scorable = sorted(
                scorable,
                key=lambda r: float(r.score if r.score is not None else 0.0),
                reverse=greater_is_better,
            )[0]

        return {
            "current_best_candidate_id": current_best_candidate_id,
            "current_best_score": current_best_score,
            "keeper_record_found": keeper_record is not None,
            "keeper_record": keeper_record.to_dict() if keeper_record else None,
            "best_scorable_candidate_id": best_scorable.candidate_id if best_scorable else None,
            "best_scorable_score": best_scorable.score if best_scorable else None,
            "metric_direction": "greater_is_better" if greater_is_better else "lower_is_better",
            "promotion_authority": "BestModelKeeper only",
        }

    def _defer(
        self,
        *,
        run_id: str,
        stage: StageName,
        metric: str,
        greater_is_better: bool,
        target_score: Optional[float],
        current_best_score: Optional[float],
        current_best_candidate_id: Optional[str],
        reason: str,
        warning: str,
    ) -> ModelComparisonReport:
        return ModelComparisonReport(
            run_id=run_id,
            stage=stage,
            decision=ReportDecision.DEFER,
            reason=reason,
            metric=metric,
            greater_is_better=greater_is_better,
            target_score=target_score,
            current_best_score=current_best_score,
            current_best_candidate_id=current_best_candidate_id,
            evaluated_candidate_count=0,
            trained_candidate_count=0,
            skipped_candidate_count=0,
            failed_candidate_count=0,
            diagnostic_candidate_count=0,
            candidate_records=[],
            ranked_candidates=[],
            keeper_summary={
                "current_best_candidate_id": current_best_candidate_id,
                "current_best_score": current_best_score,
                "keeper_record_found": False,
                "promotion_authority": "BestModelKeeper only",
            },
            comparison_findings=[],
            warnings=[warning],
            blocked_actions=self._blocked_actions(),
            artifacts_to_write=[self.config.default_artifact_name],
            trace_events_to_write=[
                "model_comparison_started",
                "model_comparison_deferred",
                "model_comparison_report_written",
            ],
            keeper_safety=self._keeper_safety(),
        )

    @staticmethod
    def _blocked_actions() -> List[JsonDict]:
        return [
            {
                "action": "promote_from_reporter",
                "reason": "Reporter is read-only. Promotion must go through BestModelKeeper.",
                "risk": "critical",
            },
            {
                "action": "export_from_reporter",
                "reason": "Reporter cannot export. Export authority must use keeper output.",
                "risk": "critical",
            },
            {
                "action": "hide_lower_scoring_candidates",
                "reason": "Lower-scoring candidates are evidence and must remain visible.",
                "risk": "high",
            },
            {
                "action": "hide_skipped_or_failed_candidates",
                "reason": "Skipped/failed candidates explain coverage and budget use.",
                "risk": "high",
            },
            {
                "action": "promote_diagnostic_only_candidate",
                "reason": "Diagnostic-only candidates are never promotable.",
                "risk": "critical",
            },
        ]

    @staticmethod
    def _keeper_safety() -> JsonDict:
        return {
            "can_promote_model": False,
            "can_export_model": False,
            "can_mutate_best_model_keeper": False,
            "promotion_rule": "BestModelKeeper only",
        }


def run_tool(context: Mapping[str, Any], output_dir: Optional[str | Path] = None) -> JsonDict:
    tool = ModelComparisonReporterTool()
    report = tool.decide(context)
    if output_dir is not None:
        tool.save_report(report, output_dir)
    return report.to_dict()


__all__ = [
    "CandidateComparisonRecord",
    "CandidateStatus",
    "ComparisonFinding",
    "ComparisonSeverity",
    "ModelComparisonReport",
    "ModelComparisonReporterConfig",
    "ModelComparisonReporterTool",
    "ReportDecision",
    "find_forbidden_context_keys",
    "metric_greater_is_better",
    "parse_candidate_records",
    "rank_candidate_records",
    "run_tool",
    "sanitize_params_summary",
    "score_is_better",
    "validate_privacy_safe_context",
]
