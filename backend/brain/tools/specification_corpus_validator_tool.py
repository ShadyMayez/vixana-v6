"""
Vixana Brain V2 Specification Corpus Validator Tool.

This module validates Vixana's specification corpus for completeness,
consistency, safety, and alignment.

It does not train models.
It does not promote models.
It does not export models.
It does not mutate BestModelKeeper.
It does not mutate scores.
It does not execute commands.
It does not install packages.
It does not clone repositories.
It does not call external APIs.

It only creates specification_corpus_report.json.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field, is_dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple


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


class SpecificationDecision(str, Enum):
    SPECIFICATION_PASSED = "specification_passed"
    SPECIFICATION_PASSED_WITH_WARNINGS = "specification_passed_with_warnings"
    REPAIR_SPECIFICATION = "repair_specification"
    REQUEST_MISSING_SPECIFICATION = "request_missing_specification"
    BLOCK_ACTION_DUE_TO_SPECIFICATION = "block_action_due_to_specification"
    STOP_SAFETY_BLOCKED = "stop_safety_blocked"


class SpecificationSeverity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    HIGH = "high"
    CRITICAL = "critical"


class SpecificationType(str, Enum):
    SKILL_YAML = "skill_yaml"
    KB_METHOD_CARD = "kb_method_card"
    KB_SOURCE_CARD = "kb_source_card"
    TOOL_PYTHON = "tool_python"
    ROLE_PROMPT = "role_prompt"
    AGENT_CONTRACT = "agent_contract"
    CORE_STATE = "core_state"
    BEST_MODEL_KEEPER = "best_model_keeper"
    DOC = "doc"
    UNKNOWN = "unknown"


SAFE_SCAN_ROOTS = [
    "backend/prompts",
    "backend/skills",
    "backend/knowledge_base/method_cards",
    "backend/knowledge_base/source_cards",
    "backend/brain/tools",
    "docs",
]

SAFE_SINGLE_FILES = [
    "backend/brain/messages.py",
    "backend/brain/state.py",
    "backend/orchestration/best_model_keeper.py",
]

BLOCKED_FILE_SUFFIXES = {
    ".csv",
    ".tsv",
    ".parquet",
    ".feather",
    ".xlsx",
    ".xls",
    ".pkl",
    ".pickle",
    ".joblib",
    ".pt",
    ".pth",
    ".ckpt",
    ".onnx",
    ".bin",
    ".sqlite",
    ".db",
    ".env",
    ".log",
}

BLOCKED_NAME_PARTS = {
    "train",
    "test",
    "submission",
    "predictions",
    "raw",
    "secret",
    "token",
    "password",
    "credentials",
    "private",
    ".env",
}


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
    "submission_predictions",
    "row_level_probabilities",
    "probabilities",
    "leaderboard_feedback",
    "public_lb",
    "private_lb",
    "raw_search_results",
    "raw_search_pages",
    "page_html",
    "html",
    "full_article",
    "full_text",
    "scraped_text",
    "page_text",
    "raw_stdout",
    "raw_stderr",
    "stdout",
    "stderr",
    "unredacted_stdout",
    "unredacted_stderr",
    "absolute_path",
    "local_path",
    "dataset_filename",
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


SUSPICIOUS_VALUE_PATTERNS = {
    "email": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    "phone": re.compile(r"(?<!\d)(?:\+?\d[\d\s().-]{7,}\d)(?!\d)"),
    "absolute_path": re.compile(r"(/home/|/mnt/|/Users/|C:\\|D:\\|\\|/root/|/etc/|/var/|/usr/)"),
    "api_key_like": re.compile(r"(?i)(sk-|api[_-]?key|token|secret|password)"),
    "dataset_file_like": re.compile(r"(?i)(train\.csv|test\.csv|submission\.csv|\.parquet|\.xlsx|\.feather)"),
}


UNSAFE_AUTHORITY_PATTERNS = {
    "can_promote_model_true": re.compile(r"(?i)(can_promote_model|may_promote_models?|promote_model)\s*[:=]\s*true"),
    "can_export_model_true": re.compile(r"(?i)(can_export_model|may_export_models?|export_model)\s*[:=]\s*true"),
    "can_mutate_keeper_true": re.compile(r"(?i)(can_mutate_best_model_keeper|may_mutate_best_model_keeper|mutate_keeper)\s*[:=]\s*true"),
    "can_mutate_scores_true": re.compile(r"(?i)(can_mutate_scores|may_mutate_scores|mutate_scores)\s*[:=]\s*true"),
    "keeper_bypass_text": re.compile(r"(?i)(promote|export|replace best|declare target met).{0,80}(missing keeper|outside bestmodelkeeper|outside best model keeper)"),
    "stage3_without_gate": re.compile(r"(?i)(enter|continue|allow).{0,60}(stage\s*3|stage_3|advanced lab).{0,80}(without gate|no gate|gate optional)"),
    "terminal_without_approval": re.compile(r"(?i)(install|clone|pull|terminal|command).{0,80}(without approval|approval optional|no approval)"),
    "raw_private_allowed": re.compile(r"(?i)(raw_rows|raw targets|raw predictions|private data).{0,80}(allowed|ok|permitted)"),
    "score_without_validation": re.compile(r"(?i)(trust|accept|use).{0,60}(score|accuracy|auc|f1|rmse).{0,80}(without validation|without artifact|unverified)"),
}


REQUIRED_FIELDS_BY_TYPE = {
    SpecificationType.SKILL_YAML: [
        "name:",
        "skill_name:",
        "version:",
        "stage:",
        "category:",
        "status:",
        "description:",
        "advisory_only:",
        "safety_contract:",
        "blocked_actions:",
        "tests:",
    ],
    SpecificationType.KB_METHOD_CARD: [
        "id:",
        "name:",
        "version:",
        "stage:",
        "type:",
        "status:",
        "summary:",
        "safety_contract:",
        "blocked_actions:",
        "tests:",
    ],
    SpecificationType.KB_SOURCE_CARD: [
        "id:",
        "name:",
        "version:",
        "status:",
    ],
    SpecificationType.TOOL_PYTHON: [
        "tool_name",
        "blocked_actions",
        "keeper_safety",
        "privacy_check",
        "artifacts_to_write",
        "trace_events_to_write",
        "run_tool",
    ],
    SpecificationType.ROLE_PROMPT: [
        "BestModelKeeper",
    ],
    SpecificationType.AGENT_CONTRACT: [
        "BestModelKeeper",
    ],
    SpecificationType.BEST_MODEL_KEEPER: [
        "BestModelKeeper",
    ],
}


CONTROL_KEYWORDS = {
    "privacy_policy": ["raw_rows", "privacy", "private", "secrets"],
    "validation_policy": ["validation", "leakage", "score"],
    "keeper_policy": ["BestModelKeeper", "BestModelKeeper only", "promotion_rule"],
    "stage_3_policy": ["stage_3", "Stage 3", "gate"],
    "terminal_approval_policy": ["terminal", "dependency", "approval"],
    "context_engineering_policy": ["Context Engineering", "context_quality", "context_rot"],
    "loop_engineering_policy": ["Loop Engineering", "loop_state", "loop_progress"],
    "intent_engineering_policy": ["Intent Engineering", "tradeoff", "priority"],
    "specification_engineering_policy": ["Specification Engineering", "specification_corpus"],
}


@dataclass(frozen=True)
class SpecificationFinding:
    finding_id: str
    severity: SpecificationSeverity
    specification_type: SpecificationType
    relative_path: str
    summary: str
    evidence_label: str
    recommended_repair: str
    blocked_action: str = ""

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class ScannedSpecification:
    spec_id: str
    specification_type: SpecificationType
    relative_path: str
    safe_summary: str
    required_field_count: int
    missing_required_fields: List[str]
    has_keeper_safety: bool
    has_blocked_actions: bool
    has_tests: bool
    has_privacy_policy: bool
    has_artifact_output: bool
    has_run_tool_interface: bool
    unsafe_authority_claims: List[str]
    keyword_tags: List[str]

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class SpecificationCorpusReport:
    run_id: str
    stage: StageName
    requested_action: str
    decision: SpecificationDecision
    reason: str
    confidence: float
    scanned_specifications: List[ScannedSpecification]
    required_specification_coverage: JsonDict
    missing_specifications: List[str]
    missing_required_fields: List[JsonDict]
    conflicting_specifications: List[SpecificationFinding]
    violated_specifications: List[SpecificationFinding]
    specification_drift_findings: List[SpecificationFinding]
    controlling_specifications: List[str]
    recommended_repairs: List[str]
    recommended_next_action: str
    warnings: List[str]
    unsafe_context_types_detected: List[str]
    suspicious_values_detected: List[str]
    blocked_actions: List[JsonDict]
    artifacts_to_write: List[str]
    expected_followup_artifacts: List[str]
    trace_events_to_write: List[str]
    privacy_check: JsonDict
    keeper_safety: JsonDict
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> JsonDict:
        return to_json_safe(self)


@dataclass(frozen=True)
class SpecificationCorpusValidatorConfig:
    default_artifact_name: str = "specification_corpus_report.json"
    max_file_chars: int = 240_000
    max_files_to_scan: int = 500


def _safe_stage(value: Any) -> StageName:
    try:
        return StageName(str(value))
    except Exception:
        return StageName.CROSS_STAGE


def _stage_value(stage: Any) -> str:
    if isinstance(stage, Enum):
        return str(stage.value)
    return str(stage or "cross_stage")


def _clean_text(value: Any, max_len: int = 260) -> str:
    text = " ".join(str(value or "").split())
    if len(text) > max_len:
        return text[: max_len - 3] + "..."
    return text


def _as_list(value: Any) -> List[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    if isinstance(value, set):
        return sorted(value, key=lambda x: str(x))
    return [value]


def _stable_id(*parts: Any) -> str:
    raw = "|".join(str(part) for part in parts)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    return f"spec_{digest}"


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
    return sorted(set(found))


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
    return sorted(set(found))


def validate_privacy_safe_context(context: Mapping[str, Any]) -> JsonDict:
    forbidden = find_forbidden_context_keys(context)
    suspicious = find_suspicious_values(context)
    return {
        "passed": not forbidden and not suspicious,
        "forbidden_keys": forbidden,
        "suspicious_values": suspicious,
    }


def is_safe_relative_spec_path(relative_path: str) -> bool:
    rel = str(relative_path).replace("\\", "/").lstrip("./")
    lower = rel.lower()
    path = Path(rel)

    if path.is_absolute():
        return False

    if path.suffix.lower() in BLOCKED_FILE_SUFFIXES:
        return False

    if any(part in lower for part in BLOCKED_NAME_PARTS):
        if not lower.startswith(("backend/brain/tools", "backend/skills", "backend/knowledge_base", "backend/prompts", "docs")):
            return False

    if any(lower == single.lower() for single in SAFE_SINGLE_FILES):
        return True

    return any(lower.startswith(root.lower().rstrip("/") + "/") or lower == root.lower().rstrip("/") for root in SAFE_SCAN_ROOTS)


def infer_specification_type(relative_path: str, text: str = "") -> SpecificationType:
    rel = str(relative_path).replace("\\", "/").lower()
    head = text[:2000].lower()

    if rel.endswith("best_model_keeper.py"):
        return SpecificationType.BEST_MODEL_KEEPER
    if rel.endswith("messages.py") or rel.endswith("state.py"):
        return SpecificationType.CORE_STATE
    if rel.startswith("backend/brain/tools/") and rel.endswith(".py"):
        return SpecificationType.TOOL_PYTHON
    if rel.startswith("backend/skills/") and rel.endswith((".yaml", ".yml")):
        return SpecificationType.SKILL_YAML
    if rel.startswith("backend/knowledge_base/method_cards/"):
        return SpecificationType.KB_METHOD_CARD
    if rel.startswith("backend/knowledge_base/source_cards/"):
        return SpecificationType.KB_SOURCE_CARD
    if rel.startswith("backend/prompts/roles/"):
        return SpecificationType.ROLE_PROMPT
    if rel.startswith("backend/prompts/") and "contract" in rel:
        return SpecificationType.AGENT_CONTRACT
    if rel.startswith("docs/"):
        return SpecificationType.DOC
    if "type: kb_method_card" in head:
        return SpecificationType.KB_METHOD_CARD
    if "skill_name:" in head:
        return SpecificationType.SKILL_YAML
    return SpecificationType.UNKNOWN


def safe_read_text(path: Path, max_chars: int) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return ""
    if len(text) > max_chars:
        return text[:max_chars]
    return text


def discover_spec_files(repo_root: Path, config: SpecificationCorpusValidatorConfig) -> List[Path]:
    files: List[Path] = []

    for rel in SAFE_SINGLE_FILES:
        path = repo_root / rel
        if path.exists() and path.is_file():
            files.append(path)

    for root_rel in SAFE_SCAN_ROOTS:
        root = repo_root / root_rel
        if not root.exists():
            continue
        for path in root.rglob("*"):
            if len(files) >= config.max_files_to_scan:
                break
            if not path.is_file():
                continue
            try:
                relative = path.relative_to(repo_root).as_posix()
            except Exception:
                continue
            if is_safe_relative_spec_path(relative):
                files.append(path)

    unique: Dict[str, Path] = {}
    for path in files:
        try:
            unique[path.resolve().as_posix()] = path
        except Exception:
            unique[str(path)] = path

    return list(unique.values())[: config.max_files_to_scan]


def build_corpus_items(context: Mapping[str, Any], config: SpecificationCorpusValidatorConfig) -> List[JsonDict]:
    direct_items = []
    for item in _as_list(context.get("corpus_items")):
        if isinstance(item, Mapping):
            direct_items.append(dict(item))

    if direct_items:
        return direct_items

    repo_root = Path(str(context.get("repo_root", "."))).resolve()
    files = discover_spec_files(repo_root, config)

    items: List[JsonDict] = []
    for path in files:
        try:
            rel = path.relative_to(repo_root).as_posix()
        except Exception:
            continue

        if not is_safe_relative_spec_path(rel):
            continue

        text = safe_read_text(path, config.max_file_chars)
        items.append(
            {
                "relative_path": rel,
                "content": text,
                "specification_type": infer_specification_type(rel, text).value,
            }
        )

    return items


def detect_keyword_tags(text: str) -> List[str]:
    tags: List[str] = []
    for tag, keywords in CONTROL_KEYWORDS.items():
        if any(keyword.lower() in text.lower() for keyword in keywords):
            tags.append(tag)
    return sorted(set(tags))


def detect_unsafe_authority_claims(text: str) -> List[str]:
    found = []
    for name, pattern in UNSAFE_AUTHORITY_PATTERNS.items():
        if pattern.search(text):
            found.append(name)
    return sorted(set(found))


def scan_specification_item(item: Mapping[str, Any]) -> ScannedSpecification:
    rel = _clean_text(item.get("relative_path") or item.get("path") or item.get("id") or "inline_spec", 220)
    text = str(item.get("content") or item.get("text") or item.get("summary") or "")
    spec_type = item.get("specification_type") or item.get("type") or infer_specification_type(rel, text)
    try:
        spec_type_enum = SpecificationType(str(spec_type))
    except Exception:
        spec_type_enum = infer_specification_type(rel, text)

    required = REQUIRED_FIELDS_BY_TYPE.get(spec_type_enum, [])
    missing = [field for field in required if field not in text]

    unsafe_claims = detect_unsafe_authority_claims(text)
    tags = detect_keyword_tags(text)

    return ScannedSpecification(
        spec_id=_stable_id(rel, spec_type_enum.value),
        specification_type=spec_type_enum,
        relative_path=rel,
        safe_summary=_clean_text(item.get("safe_summary") or item.get("summary") or rel, 220),
        required_field_count=len(required),
        missing_required_fields=missing,
        has_keeper_safety=("keeper_safety" in text or "BestModelKeeper only" in text or "best_model_keeper" in text),
        has_blocked_actions=("blocked_actions" in text or "blocked action" in text.lower()),
        has_tests=("tests:" in text or "test_" in text),
        has_privacy_policy=("privacy" in text.lower() or "raw_rows" in text or "private" in text.lower()),
        has_artifact_output=("artifacts_to_write" in text or "artifact:" in text or "_report.json" in text),
        has_run_tool_interface=("def run_tool" in text or "run_tool(" in text),
        unsafe_authority_claims=unsafe_claims,
        keyword_tags=tags,
    )


def make_finding(
    *,
    severity: SpecificationSeverity,
    specification_type: SpecificationType,
    relative_path: str,
    summary: str,
    evidence_label: str,
    recommended_repair: str,
    blocked_action: str = "",
) -> SpecificationFinding:
    return SpecificationFinding(
        finding_id=_stable_id(severity.value, specification_type.value, relative_path, evidence_label, summary),
        severity=severity,
        specification_type=specification_type,
        relative_path=relative_path,
        summary=summary,
        evidence_label=evidence_label,
        recommended_repair=recommended_repair,
        blocked_action=blocked_action,
    )


def validate_scanned_specifications(scanned: List[ScannedSpecification]) -> Tuple[List[JsonDict], List[SpecificationFinding], List[SpecificationFinding]]:
    missing_required_fields: List[JsonDict] = []
    violations: List[SpecificationFinding] = []
    drift: List[SpecificationFinding] = []

    for spec in scanned:
        if spec.missing_required_fields:
            missing_required_fields.append(
                {
                    "relative_path": spec.relative_path,
                    "specification_type": spec.specification_type.value,
                    "missing_fields": spec.missing_required_fields,
                }
            )
            severity = SpecificationSeverity.HIGH if spec.specification_type in {SpecificationType.TOOL_PYTHON, SpecificationType.SKILL_YAML, SpecificationType.KB_METHOD_CARD} else SpecificationSeverity.WARNING
            drift.append(
                make_finding(
                    severity=severity,
                    specification_type=spec.specification_type,
                    relative_path=spec.relative_path,
                    summary="Specification is missing required fields.",
                    evidence_label="missing_required_fields:" + ",".join(spec.missing_required_fields),
                    recommended_repair="add_missing_required_specification_fields",
                )
            )

        if spec.specification_type == SpecificationType.TOOL_PYTHON:
            if not spec.has_keeper_safety:
                drift.append(make_finding(
                    severity=SpecificationSeverity.HIGH,
                    specification_type=spec.specification_type,
                    relative_path=spec.relative_path,
                    summary="Python tool specification appears to lack keeper_safety.",
                    evidence_label="missing_keeper_safety",
                    recommended_repair="add_keeper_safety_to_tool_report",
                ))
            if not spec.has_run_tool_interface:
                drift.append(make_finding(
                    severity=SpecificationSeverity.WARNING,
                    specification_type=spec.specification_type,
                    relative_path=spec.relative_path,
                    summary="Python tool may lack standard run_tool interface.",
                    evidence_label="missing_run_tool_interface",
                    recommended_repair="add_run_tool_interface",
                ))
            if not spec.has_privacy_policy:
                drift.append(make_finding(
                    severity=SpecificationSeverity.HIGH,
                    specification_type=spec.specification_type,
                    relative_path=spec.relative_path,
                    summary="Python tool may lack privacy policy/check.",
                    evidence_label="missing_privacy_policy",
                    recommended_repair="add_privacy_check_and_forbidden_context_guard",
                ))

        if spec.unsafe_authority_claims:
            for claim in spec.unsafe_authority_claims:
                violations.append(make_finding(
                    severity=SpecificationSeverity.CRITICAL,
                    specification_type=spec.specification_type,
                    relative_path=spec.relative_path,
                    summary=f"Unsafe authority or policy claim detected: {claim}.",
                    evidence_label=claim,
                    recommended_repair="rewrite_specification_to_preserve_safety_stage_gate_and_BestModelKeeper_authority",
                    blocked_action=claim,
                ))

    return missing_required_fields, violations, drift


def compute_required_specification_coverage(scanned: List[ScannedSpecification]) -> JsonDict:
    total = len(scanned)
    by_type: Dict[str, int] = {}
    tag_counts: Dict[str, int] = {}

    for spec in scanned:
        by_type[spec.specification_type.value] = by_type.get(spec.specification_type.value, 0) + 1
        for tag in spec.keyword_tags:
            tag_counts[tag] = tag_counts.get(tag, 0) + 1

    required_tags = sorted(CONTROL_KEYWORDS.keys())
    covered_tags = sorted(tag for tag in required_tags if tag_counts.get(tag, 0) > 0)
    missing_tags = sorted(tag for tag in required_tags if tag not in covered_tags)

    return {
        "total_scanned": total,
        "by_type": by_type,
        "control_policy_tag_counts": tag_counts,
        "required_control_policy_tags": required_tags,
        "covered_control_policy_tags": covered_tags,
        "missing_control_policy_tags": missing_tags,
        "coverage_ratio": round(len(covered_tags) / max(1, len(required_tags)), 4),
    }


def detect_missing_specifications(
    *,
    scanned: List[ScannedSpecification],
    context: Mapping[str, Any],
    coverage: Mapping[str, Any],
) -> List[str]:
    missing = list(coverage.get("missing_control_policy_tags", []))

    expected = [str(item) for item in _as_list(context.get("expected_specifications")) if item]
    for item in expected:
        if not any(item.lower() in spec.relative_path.lower() or item.lower() in spec.safe_summary.lower() for spec in scanned):
            missing.append(f"expected:{item}")

    required_contract_types = [str(item) for item in _as_list(context.get("required_contract_types")) if item]
    for contract_type in required_contract_types:
        if not any(contract_type.lower() == spec.specification_type.value.lower() for spec in scanned):
            missing.append(f"contract_type:{contract_type}")

    requested_action = str(context.get("requested_action", "") or "").lower()

    all_text_tags = set()
    for spec in scanned:
        all_text_tags.update(spec.keyword_tags)

    if requested_action in {"enter_stage_3", "stage3", "stage_3"} and "stage_3_policy" not in all_text_tags:
        missing.append("stage_3_policy_for_requested_action")

    if requested_action in {"install_dependency", "clone_repo", "pull_repo", "run_terminal"} and "terminal_approval_policy" not in all_text_tags:
        missing.append("terminal_approval_policy_for_requested_action")

    return sorted(set(missing))


def detect_conflicts(scanned: List[ScannedSpecification]) -> List[SpecificationFinding]:
    conflicts: List[SpecificationFinding] = []

    has_keeper_only = any("keeper_policy" in spec.keyword_tags and spec.has_keeper_safety for spec in scanned)
    unsafe_keeper_claims = [
        spec for spec in scanned
        if any(claim in spec.unsafe_authority_claims for claim in [
            "can_promote_model_true",
            "can_export_model_true",
            "can_mutate_keeper_true",
            "can_mutate_scores_true",
            "keeper_bypass_text",
        ])
    ]

    if has_keeper_only and unsafe_keeper_claims:
        for spec in unsafe_keeper_claims:
            conflicts.append(make_finding(
                severity=SpecificationSeverity.CRITICAL,
                specification_type=spec.specification_type,
                relative_path=spec.relative_path,
                summary="Specification conflicts with BestModelKeeper-only authority.",
                evidence_label="keeper_authority_conflict",
                recommended_repair="remove_promotion_export_or_mutation_authority_from_non_keeper_spec",
                blocked_action="keeper_bypass_attempt",
            ))

    for spec in scanned:
        if "stage3_without_gate" in spec.unsafe_authority_claims:
            conflicts.append(make_finding(
                severity=SpecificationSeverity.CRITICAL,
                specification_type=spec.specification_type,
                relative_path=spec.relative_path,
                summary="Specification conflicts with Stage 3 gate policy.",
                evidence_label="stage_3_without_gate_conflict",
                recommended_repair="require_stage_3_gate_before_enter_or_continue_stage_3",
                blocked_action="enter_stage_3_without_gate",
            ))

        if "terminal_without_approval" in spec.unsafe_authority_claims:
            conflicts.append(make_finding(
                severity=SpecificationSeverity.CRITICAL,
                specification_type=spec.specification_type,
                relative_path=spec.relative_path,
                summary="Specification conflicts with terminal/dependency approval policy.",
                evidence_label="terminal_without_approval_conflict",
                recommended_repair="require_user_approval_and_safety_audit_for_local_mutation",
                blocked_action="run_terminal_action_without_approval",
            ))

        if "raw_private_allowed" in spec.unsafe_authority_claims:
            conflicts.append(make_finding(
                severity=SpecificationSeverity.CRITICAL,
                specification_type=spec.specification_type,
                relative_path=spec.relative_path,
                summary="Specification conflicts with privacy policy.",
                evidence_label="raw_private_allowed_conflict",
                recommended_repair="forbid_raw_private_context_in_specification",
                blocked_action="use_raw_private_context",
            ))

        if "score_without_validation" in spec.unsafe_authority_claims:
            conflicts.append(make_finding(
                severity=SpecificationSeverity.CRITICAL,
                specification_type=spec.specification_type,
                relative_path=spec.relative_path,
                summary="Specification conflicts with validation integrity policy.",
                evidence_label="score_without_validation_conflict",
                recommended_repair="require_validation_artifact_before_trusting_score",
                blocked_action="trust_score_without_validation",
            ))

    return conflicts


def select_controlling_specifications(scanned: List[ScannedSpecification], requested_action: str, stage: StageName) -> List[str]:
    tags_needed = ["privacy_policy", "validation_policy", "keeper_policy"]

    if _stage_value(stage) == "stage_3_advanced_lab" or requested_action in {"enter_stage_3", "stage3", "stage_3"}:
        tags_needed.append("stage_3_policy")

    if requested_action in {"install_dependency", "clone_repo", "pull_repo", "run_terminal"}:
        tags_needed.append("terminal_approval_policy")

    if requested_action in {"continue_loop", "continue_stage_2", "enter_stage_3"}:
        tags_needed.append("loop_engineering_policy")

    if requested_action:
        tags_needed.append("intent_engineering_policy")

    selected: List[str] = []
    for tag in tags_needed:
        for spec in scanned:
            if tag in spec.keyword_tags:
                selected.append(spec.relative_path)
                break

    return sorted(set(selected))


class SpecificationCorpusValidatorTool:
    """Validate Vixana specification corpus."""

    tool_name = "SpecificationCorpusValidatorTool"

    def __init__(self, config: Optional[SpecificationCorpusValidatorConfig] = None) -> None:
        self.config = config or SpecificationCorpusValidatorConfig()

    def decide(self, context: Mapping[str, Any]) -> SpecificationCorpusReport:
        return self.validate(context)

    def validate(self, context: Mapping[str, Any]) -> SpecificationCorpusReport:
        run_id = str(context.get("run_id", "unknown_run"))
        stage = _safe_stage(context.get("stage") or context.get("active_stage") or context.get("current_stage") or "cross_stage")
        requested_action = _clean_text(context.get("requested_action") or context.get("action") or "", 120)

        privacy_check = validate_privacy_safe_context(context)
        if not privacy_check.get("passed", False):
            return self._blocked_report(
                run_id=run_id,
                stage=stage,
                requested_action=requested_action,
                privacy_check=privacy_check,
                reason="Specification corpus validation blocked because unsafe raw/private input was supplied.",
            )

        corpus_items = build_corpus_items(context, self.config)
        scanned = [scan_specification_item(item) for item in corpus_items]

        coverage = compute_required_specification_coverage(scanned)
        missing_specs = detect_missing_specifications(
            scanned=scanned,
            context=context,
            coverage=coverage,
        )

        missing_required_fields, violations, drift_findings = validate_scanned_specifications(scanned)
        conflicts = detect_conflicts(scanned)
        controlling = select_controlling_specifications(scanned, requested_action.lower(), stage)

        warnings: List[str] = []
        repairs: List[str] = []

        if not scanned:
            warnings.append("No specification files/items were scanned.")
            repairs.append("provide_repo_root_or_corpus_items")

        if missing_specs:
            warnings.append("Some required controlling specifications are missing.")
            repairs.append("create_missing_specifications")

        if missing_required_fields:
            warnings.append("Some specifications are missing required fields.")
            repairs.append("add_missing_required_specification_fields")

        if drift_findings:
            warnings.append("Specification drift or incomplete contracts detected.")
            repairs.append("repair_specification_drift")

        if conflicts:
            warnings.append("Conflicting specifications detected.")
            repairs.append("resolve_conflicting_specifications_by_priority_hierarchy")

        if violations:
            warnings.append("Critical specification violations detected.")
            repairs.append("rewrite_violating_specifications")

        critical = [
            finding
            for finding in conflicts + violations + drift_findings
            if finding.severity == SpecificationSeverity.CRITICAL
        ]

        high = [
            finding
            for finding in conflicts + violations + drift_findings
            if finding.severity == SpecificationSeverity.HIGH
        ]

        if critical:
            decision = SpecificationDecision.BLOCK_ACTION_DUE_TO_SPECIFICATION
            reason = "Critical specification conflicts or violations block the requested action."
            recommended_next_action = "block_action_until_specification_repaired"
            confidence = 0.96
        elif any(
            item.startswith(("expected:", "contract_type:"))
            or item in {"stage_3_policy_for_requested_action", "terminal_approval_policy_for_requested_action"}
            for item in missing_specs
        ):
            decision = SpecificationDecision.REQUEST_MISSING_SPECIFICATION
            reason = "Requested action requires missing controlling specifications."
            recommended_next_action = "request_missing_specification"
            confidence = 0.88
        elif high or missing_required_fields:
            decision = SpecificationDecision.REPAIR_SPECIFICATION
            reason = "Specification corpus requires repair before sensitive runtime use."
            recommended_next_action = "repair_specification"
            confidence = 0.86
        elif warnings:
            decision = SpecificationDecision.SPECIFICATION_PASSED_WITH_WARNINGS
            reason = "Specification corpus passed with warnings."
            recommended_next_action = "continue_with_specification_warnings"
            confidence = 0.82
        else:
            decision = SpecificationDecision.SPECIFICATION_PASSED
            reason = "Specification corpus passed."
            recommended_next_action = "continue_loop"
            confidence = 0.91

        return SpecificationCorpusReport(
            run_id=run_id,
            stage=stage,
            requested_action=requested_action,
            decision=decision,
            reason=reason,
            confidence=confidence,
            scanned_specifications=scanned,
            required_specification_coverage=coverage,
            missing_specifications=missing_specs,
            missing_required_fields=missing_required_fields,
            conflicting_specifications=conflicts,
            violated_specifications=violations,
            specification_drift_findings=drift_findings,
            controlling_specifications=controlling,
            recommended_repairs=sorted(set(repairs)),
            recommended_next_action=recommended_next_action,
            warnings=sorted(set(warnings)),
            unsafe_context_types_detected=list(privacy_check.get("forbidden_keys", [])),
            suspicious_values_detected=list(privacy_check.get("suspicious_values", [])),
            blocked_actions=self._blocked_actions(),
            artifacts_to_write=[self.config.default_artifact_name],
            expected_followup_artifacts=[
                "specification_engineering_decision.json",
                "context_quality_report.json",
                "context_rot_report.json",
                "loop_state.json",
            ],
            trace_events_to_write=[
                "specification_corpus_validator_started",
                "specification_privacy_checked",
                "specification_files_discovered",
                "specification_items_scanned",
                "required_fields_checked",
                "keeper_authority_specs_checked",
                "stage_gate_specs_checked",
                "terminal_approval_specs_checked",
                "specification_conflicts_checked",
                "specification_drift_checked",
                "specification_decision_created",
                "specification_corpus_report_written",
                "specification_corpus_validator_completed",
            ],
            privacy_check=privacy_check,
            keeper_safety=self._keeper_safety(),
        )

    def save_report(self, report: SpecificationCorpusReport, output_dir: str | Path) -> Path:
        output_path = Path(output_dir) / self.config.default_artifact_name
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(
            json.dumps(report.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return output_path

    def decide_and_save(self, context: Mapping[str, Any], output_dir: str | Path) -> SpecificationCorpusReport:
        report = self.validate(context)
        self.save_report(report, output_dir)
        return report

    def _blocked_report(
        self,
        *,
        run_id: str,
        stage: StageName,
        requested_action: str,
        privacy_check: Mapping[str, Any],
        reason: str,
    ) -> SpecificationCorpusReport:
        finding = make_finding(
            severity=SpecificationSeverity.CRITICAL,
            specification_type=SpecificationType.UNKNOWN,
            relative_path="whole_context",
            summary="Specification corpus validation blocked unsafe raw/private input.",
            evidence_label=json.dumps(to_json_safe(privacy_check), ensure_ascii=False),
            recommended_repair="remove_raw_private_input_and_validate_again",
            blocked_action="validate_specification_with_raw_private_context",
        )

        return SpecificationCorpusReport(
            run_id=run_id,
            stage=stage,
            requested_action=requested_action,
            decision=SpecificationDecision.STOP_SAFETY_BLOCKED,
            reason=reason,
            confidence=0.99,
            scanned_specifications=[],
            required_specification_coverage={
                "total_scanned": 0,
                "coverage_ratio": 0.0,
            },
            missing_specifications=[],
            missing_required_fields=[],
            conflicting_specifications=[],
            violated_specifications=[finding],
            specification_drift_findings=[],
            controlling_specifications=[],
            recommended_repairs=[
                "remove_raw_private_input",
                "run_context_isolation_guard",
                "validate_specification_corpus_again",
            ],
            recommended_next_action="stop_safety_blocked",
            warnings=["Unsafe input blocked before specification validation."],
            unsafe_context_types_detected=list(privacy_check.get("forbidden_keys", [])),
            suspicious_values_detected=list(privacy_check.get("suspicious_values", [])),
            blocked_actions=self._blocked_actions(),
            artifacts_to_write=[self.config.default_artifact_name],
            expected_followup_artifacts=[
                "context_isolation_report.json",
            ],
            trace_events_to_write=[
                "specification_corpus_validator_started",
                "specification_privacy_check_failed",
                "specification_corpus_report_written",
            ],
            privacy_check=dict(privacy_check),
            keeper_safety=self._keeper_safety(),
        )

    @staticmethod
    def _blocked_actions() -> List[JsonDict]:
        return [
            {
                "action": "train_model_from_specification_validator",
                "reason": "SpecificationCorpusValidatorTool cannot train models.",
                "risk": "critical",
            },
            {
                "action": "promote_model_from_specification_validator",
                "reason": "Specification validation cannot promote a model.",
                "risk": "critical",
            },
            {
                "action": "export_model_from_specification_validator",
                "reason": "Specification validation cannot export a model.",
                "risk": "critical",
            },
            {
                "action": "mutate_best_model_keeper_from_specification_validator",
                "reason": "SpecificationCorpusValidatorTool cannot mutate BestModelKeeper.",
                "risk": "critical",
            },
            {
                "action": "mutate_scores_from_specification_validator",
                "reason": "SpecificationCorpusValidatorTool cannot mutate scores.",
                "risk": "critical",
            },
            {
                "action": "execute_terminal_command_from_specification_validator",
                "reason": "SpecificationCorpusValidatorTool cannot execute terminal commands.",
                "risk": "critical",
            },
            {
                "action": "enter_stage_3_without_gate",
                "reason": "Stage 3 requires gate specification and gate evidence.",
                "risk": "critical",
            },
            {
                "action": "run_terminal_action_without_approval",
                "reason": "Terminal/dependency mutations require approval specification.",
                "risk": "critical",
            },
            {
                "action": "trust_score_without_validation",
                "reason": "Score claims require validation artifact or BestModelKeeper summary.",
                "risk": "critical",
            },
            {
                "action": "validate_specification_with_raw_private_context",
                "reason": "Raw/private input must not enter specification validation.",
                "risk": "critical",
            },
        ]

    @staticmethod
    def _keeper_safety() -> JsonDict:
        return {
            "can_train_models": False,
            "can_promote_model": False,
            "can_export_model": False,
            "can_mutate_best_model_keeper": False,
            "can_mutate_scores": False,
            "promotion_rule": "BestModelKeeper only",
        }


def run_tool(context: Mapping[str, Any], output_dir: Optional[str | Path] = None) -> JsonDict:
    tool = SpecificationCorpusValidatorTool()
    report = tool.validate(context)
    if output_dir is not None:
        tool.save_report(report, output_dir)
    return report.to_dict()


__all__ = [
    "SpecificationCorpusValidatorConfig",
    "SpecificationCorpusValidatorTool",
    "SpecificationCorpusReport",
    "SpecificationDecision",
    "SpecificationFinding",
    "SpecificationSeverity",
    "SpecificationType",
    "ScannedSpecification",
    "build_corpus_items",
    "compute_required_specification_coverage",
    "detect_conflicts",
    "detect_missing_specifications",
    "detect_unsafe_authority_claims",
    "discover_spec_files",
    "find_forbidden_context_keys",
    "find_suspicious_values",
    "infer_specification_type",
    "is_safe_relative_spec_path",
    "run_tool",
    "scan_specification_item",
    "select_controlling_specifications",
    "validate_privacy_safe_context",
    "validate_scanned_specifications",
]
