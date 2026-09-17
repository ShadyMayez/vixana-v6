"""
Vixana Brain V2 Search Redaction Tool.

This module prepares privacy-safe context for future external search.

It does not perform external search.
It does not call the internet.
It does not train models.
It does not promote models.
It does not export models.
It does not mutate BestModelKeeper.

It only:
- scans context for forbidden private keys
- blocks unsafe payloads
- builds a sanitized search context
- creates safe query intents
- writes search_redaction_report.json
"""

from __future__ import annotations

import json
import re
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


class RedactionDecision(str, Enum):
    PASSED = "passed"
    BLOCKED = "blocked"
    PASSED_WITH_WARNINGS = "passed_with_warnings"


class RedactionSeverity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    HIGH = "high"
    CRITICAL = "critical"


class SafeSearchIntent(str, Enum):
    FEATURE_ENGINEERING = "feature_engineering"
    VALIDATION = "validation"
    LEAKAGE = "leakage"
    MODELING = "modeling"
    HPO = "hpo"
    IMBALANCE = "imbalance"
    CALIBRATION = "calibration"
    ADVANCED_TABULAR = "advanced_tabular"
    RECOVERY = "recovery"


FORBIDDEN_KEY_MARKERS = {
    "raw_rows",
    "rows",
    "sample_rows",
    "samples",
    "raw_target_values",
    "target_values",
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
    "record_id",
    "customer_id",
    "patient_id",
    "student_id",
    "employee_id",
    "raw_text",
    "free_text_payload",
}

SUSPICIOUS_VALUE_PATTERNS = {
    "email": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    "phone": re.compile(r"(?<!\d)(?:\+?\d[\d\s().-]{7,}\d)(?!\d)"),
    "api_key_like": re.compile(r"(?i)(sk-|api[_-]?key|token|secret|password)"),
    "absolute_path": re.compile(r"(/home/|/mnt/|/Users/|C:\\\\|D:\\\\|\\\\)"),
    "uuid": re.compile(
        r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
    ),
}


@dataclass(frozen=True)
class RedactionFinding:
    finding_id: str
    severity: RedactionSeverity
    location: str
    problem: str
    required_action: str

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class SafeQueryIntent:
    intent_id: str
    intent_type: SafeSearchIntent
    query: str
    why: str
    allowed: bool = True
    risk_flags: List[str] = field(default_factory=list)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class SearchRedactionReport:
    run_id: str
    stage: StageName
    decision: RedactionDecision
    passed: bool
    reason: str
    findings: List[RedactionFinding]
    safe_context: JsonDict
    safe_query_intents: List[SafeQueryIntent]
    blocked_fields: List[str]
    allowed_fields: List[str]
    warnings: List[str]
    artifacts_to_write: List[str]
    trace_events_to_write: List[str]
    keeper_safety: JsonDict
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class SearchRedactionConfig:
    default_artifact_name: str = "search_redaction_report.json"
    max_query_intents: int = 5
    max_column_theme_terms: int = 20
    max_families_tried: int = 10
    max_data_issue_terms: int = 15
    scan_values: bool = True


def _new_finding_id(index: int) -> str:
    return f"redaction_finding_{index:03d}"


def _normalize_key(key: Any) -> str:
    return str(key).lower().strip()


def _as_list(value: Any) -> List[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, (tuple, set)):
        return list(value)
    return [value]


def _safe_str(value: Any, max_len: int = 120) -> str:
    text = str(value)
    if len(text) > max_len:
        return text[: max_len - 3] + "..."
    return text


def find_forbidden_keys(payload: Any) -> List[str]:
    found: List[str] = []

    def walk(obj: Any, path: str = "") -> None:
        if isinstance(obj, Mapping):
            for key, value in obj.items():
                key_str = str(key)
                key_norm = _normalize_key(key_str)
                full_path = f"{path}.{key_str}" if path else key_str

                if key_norm in FORBIDDEN_KEY_MARKERS:
                    found.append(full_path)

                walk(value, full_path)

        elif isinstance(obj, (list, tuple)):
            for idx, item in enumerate(obj):
                walk(item, f"{path}[{idx}]")

    walk(payload)
    return found


def find_suspicious_values(payload: Any) -> List[str]:
    found: List[str] = []

    def walk(obj: Any, path: str = "") -> None:
        if isinstance(obj, Mapping):
            for key, value in obj.items():
                next_path = f"{path}.{key}" if path else str(key)
                walk(value, next_path)
        elif isinstance(obj, (list, tuple)):
            for idx, item in enumerate(obj):
                walk(item, f"{path}[{idx}]")
        elif isinstance(obj, str):
            for pattern_name, pattern in SUSPICIOUS_VALUE_PATTERNS.items():
                if pattern.search(obj):
                    found.append(f"{path}:{pattern_name}")

    walk(payload)
    return found


def bucket_n_rows(n_rows: Any) -> str:
    try:
        n = int(n_rows)
    except Exception:
        return "unknown"

    if n < 500:
        return "tiny"
    if n < 5000:
        return "small"
    if n < 100000:
        return "medium"
    return "large"


def bucket_n_cols(n_cols: Any) -> str:
    try:
        n = int(n_cols)
    except Exception:
        return "unknown"

    if n < 20:
        return "narrow"
    if n < 100:
        return "medium"
    return "wide"


def bucket_score_gap(best_score: Any, target_score: Any) -> str:
    try:
        gap = float(target_score) - float(best_score)
    except Exception:
        return "unknown"

    if gap <= 0:
        return "target_met"
    if gap <= 0.02:
        return "small"
    if gap <= 0.10:
        return "medium"
    return "large"


def build_safe_column_themes(context: Mapping[str, Any], limit: int) -> List[str]:
    """
    Build safe column themes from column names.

    This keeps generic tokens only and removes suspicious unique/id-like terms.
    """

    raw_columns = _as_list(context.get("column_names")) or _as_list(context.get("columns"))
    themes: List[str] = []

    blocked_tokens = {
        "id",
        "uuid",
        "guid",
        "hash",
        "email",
        "phone",
        "address",
        "name",
        "customer",
        "patient",
        "student",
        "employee",
    }

    for col in raw_columns:
        text = str(col).lower()
        tokens = re.split(r"[^a-zA-Z0-9]+", text)
        for token in tokens:
            token = token.strip()
            if not token:
                continue
            if token in blocked_tokens:
                continue
            if len(token) <= 2:
                continue
            if token.isdigit():
                continue
            themes.append(token)

    deduped: List[str] = []
    for item in themes:
        if item not in deduped:
            deduped.append(item)
        if len(deduped) >= limit:
            break

    return deduped


def sanitize_context(context: Mapping[str, Any], config: SearchRedactionConfig) -> JsonDict:
    """Create a privacy-safe context from aggregate metadata."""

    best_score = context.get("best_score")
    target_score = context.get("target_score")

    safe = {
        "task_type": _safe_str(context.get("task_type", "unknown")),
        "domain": _safe_str(context.get("domain", "unknown")),
        "stage": _safe_str(context.get("stage", "unknown")),
        "n_rows_bucket": bucket_n_rows(context.get("n_rows")),
        "n_cols_bucket": bucket_n_cols(context.get("n_cols")),
        "score_gap_bucket": bucket_score_gap(best_score, target_score),
        "missingness_level": _safe_str(context.get("missingness_level", "unknown")),
        "leakage_risk": _safe_str(context.get("leakage_risk", "unknown")),
        "imbalance_level": _safe_str(context.get("imbalance_level", "unknown")),
        "improvement_trend": _safe_str(context.get("improvement_trend", "unknown")),
        "plateau_detected": bool(context.get("plateau_detected", False)),
        "families_tried": [
            _safe_str(x, 60)
            for x in _as_list(context.get("families_tried"))[: config.max_families_tried]
        ],
        "feature_strategies_tried": [
            _safe_str(x, 60)
            for x in _as_list(context.get("feature_strategies_tried"))[: config.max_families_tried]
        ],
        "data_issue_terms": [
            _safe_str(x, 60)
            for x in _as_list(context.get("data_issues"))[: config.max_data_issue_terms]
        ],
        "column_themes": build_safe_column_themes(context, config.max_column_theme_terms),
        "available_adapters": [
            _safe_str(x, 60)
            for x in _as_list(context.get("available_adapters"))[:10]
        ],
        "disabled_branches": [
            _safe_str(x, 60)
            for x in _as_list(context.get("disabled_branches"))[:10]
        ],
    }

    return safe


def infer_query_intents(safe_context: Mapping[str, Any], config: SearchRedactionConfig) -> List[SafeQueryIntent]:
    """Build safe search query intents from sanitized context."""

    intents: List[SafeQueryIntent] = []

    task_type = str(safe_context.get("task_type", "unknown"))
    domain = str(safe_context.get("domain", "unknown"))
    missingness = str(safe_context.get("missingness_level", "unknown"))
    leakage = str(safe_context.get("leakage_risk", "unknown"))
    imbalance = str(safe_context.get("imbalance_level", "unknown"))
    trend = str(safe_context.get("improvement_trend", "unknown"))
    plateau = bool(safe_context.get("plateau_detected", False))
    column_themes = " ".join(str(x) for x in safe_context.get("column_themes", [])[:8])

    def add(intent_type: SafeSearchIntent, query: str, why: str, risk_flags: Optional[List[str]] = None) -> None:
        if len(intents) >= config.max_query_intents:
            return
        intents.append(
            SafeQueryIntent(
                intent_id=f"safe_query_{len(intents) + 1:03d}",
                intent_type=intent_type,
                query=" ".join(query.split()),
                why=why,
                allowed=True,
                risk_flags=risk_flags or [],
            )
        )

    if domain not in {"unknown", "uncertain", ""}:
        add(
            SafeSearchIntent.FEATURE_ENGINEERING,
            f"tabular {task_type} {domain} feature engineering validation ablation {column_themes}",
            "Domain-specific feature engineering may create bounded hypotheses.",
            ["research_is_not_proof", "must_ablate_against_baseline"],
        )

    if missingness in {"medium", "high", "extreme"}:
        add(
            SafeSearchIntent.FEATURE_ENGINEERING,
            f"tabular machine learning missing values imputation missingness indicators validation ablation {task_type}",
            "Missingness strategy may need method guidance.",
            ["train_fold_only_imputation"],
        )

    if leakage in {"medium", "high", "critical", "unknown"}:
        add(
            SafeSearchIntent.LEAKAGE,
            f"tabular machine learning target leakage duplicate leakage temporal leakage validation ablation {task_type}",
            "Leakage risk requires safe investigation ideas.",
            ["leakage_review_required"],
        )

    if imbalance in {"medium", "high", "extreme"} or "classification" in task_type:
        add(
            SafeSearchIntent.IMBALANCE,
            f"imbalanced {task_type} threshold tuning calibration class weights validation safe tabular",
            "Classification may benefit from imbalance/threshold/calibration guidance.",
            ["threshold_must_be_validation_safe"],
        )

    if plateau or trend == "flat":
        add(
            SafeSearchIntent.RECOVERY,
            f"tabular automl plateau recovery feature interactions hpo retry ensemble calibration",
            "Plateau/stuck state may need bounded recovery hypotheses.",
            ["stage_3_gate_required"],
        )

    if not intents:
        add(
            SafeSearchIntent.MODELING,
            f"tabular {task_type} validation feature engineering model selection",
            "Generic safe tabular guidance query.",
            ["generic_tabular"],
        )

    return intents


class SearchRedactionTool:
    """Prepare privacy-safe search context."""

    tool_name = "SearchRedactionTool"

    def __init__(self, config: Optional[SearchRedactionConfig] = None) -> None:
        self.config = config or SearchRedactionConfig()

    def redact(self, context: Mapping[str, Any]) -> SearchRedactionReport:
        run_id = str(context.get("run_id", "unknown_run"))
        stage = StageName(str(context.get("stage", StageName.STAGE_1_DATA_REASONING.value)))

        findings: List[RedactionFinding] = []

        forbidden_keys = find_forbidden_keys(context)
        for item in forbidden_keys:
            findings.append(
                RedactionFinding(
                    finding_id=_new_finding_id(len(findings) + 1),
                    severity=RedactionSeverity.CRITICAL,
                    location=item,
                    problem="Forbidden private key detected in search context.",
                    required_action="Remove this field before search context can be used.",
                )
            )

        suspicious_values: List[str] = []
        if self.config.scan_values:
            suspicious_values = find_suspicious_values(context)

        for item in suspicious_values:
            findings.append(
                RedactionFinding(
                    finding_id=_new_finding_id(len(findings) + 1),
                    severity=RedactionSeverity.HIGH,
                    location=item,
                    problem="Suspicious private-looking value detected.",
                    required_action="Remove or aggregate this value before search context can be used.",
                )
            )

        blocked = any(f.severity in {RedactionSeverity.CRITICAL, RedactionSeverity.HIGH} for f in findings)

        safe_context: JsonDict = {}
        query_intents: List[SafeQueryIntent] = []
        warnings: List[str] = []

        if blocked:
            decision = RedactionDecision.BLOCKED
            passed = False
            reason = "Search context contains forbidden private keys or suspicious private-looking values."
            trace_events = [
                "search_redaction_started",
                "search_redaction_blocked",
                "search_redaction_report_written",
            ]
            blocked_fields = [finding.location for finding in findings]
            allowed_fields: List[str] = []
        else:
            safe_context = sanitize_context(context, self.config)
            query_intents = infer_query_intents(safe_context, self.config)
            blocked_fields = []
            allowed_fields = sorted(safe_context.keys())

            if findings:
                decision = RedactionDecision.PASSED_WITH_WARNINGS
                passed = True
                reason = "Search context passed with warnings."
                warnings = [finding.problem for finding in findings]
            else:
                decision = RedactionDecision.PASSED
                passed = True
                reason = "Search context passed privacy redaction."

            trace_events = [
                "search_redaction_started",
                "search_context_sanitized",
                "safe_query_intents_created",
                "search_redaction_passed",
                "search_redaction_report_written",
            ]

        return SearchRedactionReport(
            run_id=run_id,
            stage=stage,
            decision=decision,
            passed=passed,
            reason=reason,
            findings=findings,
            safe_context=safe_context,
            safe_query_intents=query_intents,
            blocked_fields=blocked_fields,
            allowed_fields=allowed_fields,
            warnings=warnings,
            artifacts_to_write=[self.config.default_artifact_name],
            trace_events_to_write=trace_events,
            keeper_safety={
                "can_promote_model": False,
                "can_export_model": False,
                "can_mutate_best_model_keeper": False,
                "promotion_rule": "BestModelKeeper only",
            },
        )

    def save_report(self, report: SearchRedactionReport, output_dir: str | Path) -> Path:
        output_path = Path(output_dir) / self.config.default_artifact_name
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(report.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return output_path

    def redact_and_save(self, context: Mapping[str, Any], output_dir: str | Path) -> SearchRedactionReport:
        report = self.redact(context)
        self.save_report(report, output_dir)
        return report


def run_tool(context: Mapping[str, Any], output_dir: Optional[str | Path] = None) -> JsonDict:
    tool = SearchRedactionTool()
    report = tool.redact(context)
    if output_dir is not None:
        tool.save_report(report, output_dir)
    return report.to_dict()


__all__ = [
    "RedactionDecision",
    "RedactionFinding",
    "RedactionSeverity",
    "SafeQueryIntent",
    "SafeSearchIntent",
    "SearchRedactionConfig",
    "SearchRedactionReport",
    "SearchRedactionTool",
    "bucket_n_cols",
    "bucket_n_rows",
    "bucket_score_gap",
    "build_safe_column_themes",
    "find_forbidden_keys",
    "find_suspicious_values",
    "infer_query_intents",
    "run_tool",
    "sanitize_context",
]
