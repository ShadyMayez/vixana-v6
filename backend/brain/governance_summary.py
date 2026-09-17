"""Privacy-safe governance summary for Brain V2 API responses.

The summary produced here is display-only. It never trains models, mutates
scores, promotes candidates, exports artifacts, or changes BestModelKeeper.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Mapping

from backend.brain.governance_mode import governance_mode_label


NOT_AVAILABLE = "Not available yet"
ARTIFACT_NAMES = [
    "context_quality_report.json",
    "context_rot_report.json",
    "context_provenance_report.json",
    "loop_state.json",
    "loop_progress_report.json",
    "loop_termination_report.json",
    "specification_corpus_report.json",
    "stage_3_gate_report.json",
    "best_model_keeper_state.json",
    "context_loop_capability_catalog.json",
]


EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?<!\d)(?:\+?\d[\d\s().-]{7,}\d)(?!\d)")
API_SECRET_RE = re.compile(r"(sk-[A-Za-z0-9_-]+|(api[_-]?key|token|secret|password)\s*[:=]\s*\S+)", re.IGNORECASE)
ABS_PATH_RE = re.compile(r"(/home/|/mnt/|/Users/|/root/|/etc/|/var/|/usr/|[A-Za-z]:\\)[^\s,;\])}]+")
DATASET_FILE_RE = re.compile(r"\b(train|test|submission)\.csv\b", re.IGNORECASE)
RAW_LOG_RE = re.compile(r"(?is)(unredacted_stdout|unredacted_stderr)\s*[:=]\s*.+")
FORBIDDEN_KEYS = {
    "raw_rows",
    "raw_target_values",
    "raw_predictions",
    "row_level_probabilities",
    "submission_predictions",
    "unredacted_stdout",
    "unredacted_stderr",
}


def sanitize_governance_text(value: Any, max_len: int = 240) -> str:
    if value is None:
        return ""
    text = str(value)
    text = EMAIL_RE.sub("[redacted]", text)
    text = PHONE_RE.sub("[redacted]", text)
    text = API_SECRET_RE.sub("[redacted]", text)
    text = ABS_PATH_RE.sub("[redacted-path]", text)
    text = DATASET_FILE_RE.sub("[redacted-file]", text)
    text = RAW_LOG_RE.sub("[redacted-log]", text)
    text = re.sub(r"[\r\n\t]+", " ", text)
    text = re.sub(r"\s{2,}", " ", text).strip()
    if len(text) > max_len:
        return text[: max_len - 1] + "…"
    return text


def sanitize_artifact_label(value: Any) -> str:
    if value is None:
        return ""
    raw = str(value).split("?", 1)[0].split("#", 1)[0]
    basename = Path(raw.replace("\\", "/")).name or raw
    return sanitize_governance_text(basename, max_len=120)


def load_governance_artifact(artifact_dir: str | Path, artifact_name: str) -> dict:
    base = Path(artifact_dir)
    if not base.exists():
        return {}
    candidates = [base / artifact_name]
    candidates.extend(sorted(base.rglob(artifact_name), key=_artifact_priority))
    for path in candidates:
        if not path.is_file():
            continue
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        return loaded if isinstance(loaded, dict) else {}
    return {}


def build_governance_summary(source: Mapping[str, Any] | None = None, artifact_dir: str | Path | None = None) -> dict:
    source_dict = dict(source or {})
    governance_mode = _governance_mode_from_source(source_dict)
    governance_label = governance_mode_label(governance_mode) if governance_mode is not None else NOT_AVAILABLE
    artifacts = {} if governance_mode is False else _load_artifacts(artifact_dir)

    quality = _first_mapping(
        source_dict.get("context_quality_report"),
        source_dict.get("contextQualityReport"),
        source_dict.get("context_quality_status"),
        artifacts.get("context_quality_report.json"),
    )
    rot = _first_mapping(
        source_dict.get("context_rot_report"),
        source_dict.get("contextRotReport"),
        source_dict.get("context_rot_status"),
        artifacts.get("context_rot_report.json"),
    )
    loop_state = _first_mapping(
        source_dict.get("loop_state"),
        source_dict.get("loopState"),
        artifacts.get("loop_state.json"),
    )
    loop_progress = _first_mapping(
        source_dict.get("loop_progress_report"),
        source_dict.get("loopProgressReport"),
        artifacts.get("loop_progress_report.json"),
    )
    loop_termination = _first_mapping(
        source_dict.get("loop_termination_report"),
        source_dict.get("loopTerminationReport"),
        artifacts.get("loop_termination_report.json"),
    )
    spec = _first_mapping(
        source_dict.get("specification_corpus_report"),
        source_dict.get("specificationCorpusReport"),
        artifacts.get("specification_corpus_report.json"),
    )
    stage3_gate = _first_mapping(
        source_dict.get("stage_3_gate_report"),
        source_dict.get("stage_gate_status"),
        artifacts.get("stage_3_gate_report.json"),
    )
    keeper = _first_mapping(
        source_dict.get("best_model_keeper_summary"),
        source_dict.get("bestModelKeeperSummary"),
        source_dict.get("keeper_safety"),
        artifacts.get("best_model_keeper_state.json"),
    )
    supervisor = _mapping(source_dict.get("god_supervisor_decision"))

    stage3_gate_passed = _safe_bool(
        _first_value(
            source_dict.get("stage_3_gate_passed"),
            stage3_gate.get("stage_3_gate_passed"),
            stage3_gate.get("gate_passed"),
        )
    )
    best_score = _safe_score(
        _first_value(
            keeper.get("best_score"),
            keeper.get("current_best_score"),
            source_dict.get("best_score"),
            source_dict.get("accuracy_so_far"),
            _nested(source_dict, "metrics", "keeper_validation_score"),
            _nested(source_dict, "metrics", "accuracy"),
        )
    )
    target_score = _safe_score(_first_value(source_dict.get("target_score"), keeper.get("target_score")))
    target_met = _safe_bool(_first_value(keeper.get("target_met"), source_dict.get("target_met")))
    if target_met is None and isinstance(best_score, (int, float)) and isinstance(target_score, (int, float)):
        target_met = best_score >= target_score

    produced_artifacts = _artifact_labels(source_dict, artifact_dir, artifacts)
    warnings = _warnings(source_dict, quality, rot, loop_progress, loop_termination, spec)

    return {
        "governanceMode": governance_mode,
        "governanceModeLabel": governance_label,
        "activeStage": _status(_first_value(source_dict.get("active_stage"), source_dict.get("stage"), source_dict.get("brain_v2_stage"))),
        "activeObjective": _status(_first_value(source_dict.get("active_objective"), source_dict.get("stage_transition_reason"), supervisor.get("reason"))),
        "contextQualityStatus": _status(_first_value(quality.get("decision"), quality.get("status"), quality.get("quality_status"))),
        "contextQualityScores": _safe_scores(_first_value(quality.get("scores"), quality.get("criteria_scores"), quality.get("quality_scores"))),
        "contextRotStatus": _status(_first_value(rot.get("decision"), rot.get("status"), rot.get("rot_status"))),
        "contextRotTypes": _safe_list(_first_value(rot.get("rot_types_detected"), rot.get("rot_types"), rot.get("context_rot_risks"), rot.get("findings"))),
        "loopDecision": _status(_first_value(loop_state.get("current_decision"), loop_state.get("decision"), loop_state.get("recommended_next_action"), loop_state.get("status"), supervisor.get("decision"))),
        "loopProgressDecision": _status(_first_value(loop_progress.get("decision"), loop_progress.get("status"))),
        "loopTerminationDecision": _status(_first_value(loop_termination.get("decision"), loop_termination.get("status"))),
        "specificationValidationStatus": _status(_first_value(spec.get("decision"), spec.get("status"), spec.get("validation_status"))),
        "stage3Status": _stage3_status(stage3_gate_passed),
        "stage3GatePassed": stage3_gate_passed,
        "bestModelScore": best_score,
        "bestModelTargetMet": target_met,
        "recommendedNextAction": _status(
            _first_value(
                loop_termination.get("recommended_next_action"),
                loop_progress.get("recommended_next_action"),
                loop_state.get("recommended_next_action"),
                source_dict.get("recommended_next_action"),
                supervisor.get("next_action"),
            )
        ),
        "stopReason": sanitize_governance_text(_first_value(loop_termination.get("stop_reason"), loop_state.get("stop_reason"), source_dict.get("stop_reason"), source_dict.get("run_stop_reason"))),
        "safetyBlockerReason": sanitize_governance_text(
            _first_value(
                source_dict.get("safety_blocker_reason"),
                _nested(source_dict, "safety_status", "blocker_reason"),
                _nested(source_dict, "context_isolation_report", "blocker_reason"),
                loop_termination.get("blocker_reason"),
                loop_termination.get("reason") if "safety" in str(loop_termination.get("decision", "")).lower() else "",
            )
        ),
        "artifacts": produced_artifacts,
        "warnings": warnings,
    }


def _artifact_priority(path: Path) -> tuple[int, str]:
    text = str(path)
    if "before_final_export" in text:
        return (0, text)
    if "before_stage_3_decision" in text:
        return (1, text)
    if "before_stage_2_modeling" in text:
        return (2, text)
    return (3, text)


def _load_artifacts(artifact_dir: str | Path | None) -> dict[str, dict]:
    if artifact_dir is None:
        return {}
    return {name: load_governance_artifact(artifact_dir, name) for name in ARTIFACT_NAMES}


def _mapping(value: Any) -> dict:
    return dict(value) if isinstance(value, Mapping) else {}


def _first_mapping(*values: Any) -> dict:
    for value in values:
        if isinstance(value, Mapping):
            return dict(value)
    return {}


def _first_value(*values: Any) -> Any:
    for value in values:
        if value is not None and value != "":
            return value
    return None


def _nested(mapping: Mapping[str, Any], *keys: str) -> Any:
    current: Any = mapping
    for key in keys:
        if not isinstance(current, Mapping):
            return None
        current = current.get(key)
    return current


def _status(value: Any) -> str:
    text = sanitize_governance_text(value)
    return text or NOT_AVAILABLE


def _safe_bool(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"true", "1", "yes", "on", "passed", "pass", "met", "target_met", "unlocked"}:
            return True
        if normalized in {"false", "0", "no", "off", "failed", "fail", "blocked", "locked", "not_met"}:
            return False
    return None


def _governance_mode_from_source(source: Mapping[str, Any]) -> bool | None:
    for key in ("governance_mode", "governanceMode"):
        if key in source:
            return _safe_bool(source.get(key))
    summary = source.get("governance_summary")
    if isinstance(summary, Mapping):
        for key in ("governanceMode", "governance_mode"):
            if key in summary:
                return _safe_bool(summary.get(key))
    return None


def _safe_score(value: Any) -> float | str | None:
    if isinstance(value, bool) or value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value))
    except Exception:
        return sanitize_governance_text(value)


def _safe_scores(value: Any) -> dict:
    if not isinstance(value, Mapping):
        return {}
    out: dict[str, float | str | None] = {}
    for key, item in value.items():
        safe_key = sanitize_governance_text(key, max_len=80)
        if not safe_key:
            continue
        out[safe_key] = _safe_score(item)
    return out


def _safe_list(value: Any, limit: int = 20) -> list[str]:
    if value is None:
        return []
    items = value if isinstance(value, list) else [value]
    out: list[str] = []
    for item in items:
        text = sanitize_governance_text(item)
        if text and text not in out:
            out.append(text)
        if len(out) >= limit:
            break
    return out


def _warnings(*reports: Any) -> list[str]:
    warnings: list[str] = []
    for report in reports:
        mapping = _mapping(report)
        values = []
        if "warnings" in mapping:
            values.append(mapping.get("warnings"))
        if "warning" in mapping:
            values.append(mapping.get("warning"))
        for value in values:
            for item in _safe_list(value, limit=20):
                if item and item not in warnings:
                    warnings.append(item)
                if len(warnings) >= 20:
                    return warnings
    return warnings


def _artifact_labels(source: Mapping[str, Any], artifact_dir: str | Path | None, loaded_artifacts: Mapping[str, dict]) -> list[str]:
    labels: list[str] = []

    def add(value: Any) -> None:
        if isinstance(value, Mapping):
            for nested_value in value.values():
                add(nested_value)
            return
        if isinstance(value, list):
            for nested_value in value:
                add(nested_value)
            return
        if isinstance(value, str):
            label = sanitize_artifact_label(value)
            if label and label not in labels:
                labels.append(label)

    add(source.get("artifacts"))
    for key, value in source.items():
        if key.endswith("_path") or key.endswith("Path") or "artifact" in key:
            add(value)
    if artifact_dir is not None:
        for name, report in loaded_artifacts.items():
            if report and name not in labels:
                labels.append(name)
    return labels[:20]


def _stage3_status(gate_passed: bool | None) -> str:
    if gate_passed is True:
        return "Unlocked"
    if gate_passed is False:
        return "Locked"
    return NOT_AVAILABLE


__all__ = [
    "build_governance_summary",
    "load_governance_artifact",
    "sanitize_artifact_label",
    "sanitize_governance_text",
]
