from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any


PRIVATE_KEYS = {
    "raw_rows",
    "raw_target_values",
    "raw_predictions",
    "row_level_probabilities",
    "submission_predictions",
    "unredacted_stdout",
    "unredacted_stderr",
    "train.csv",
    "test.csv",
    "submission.csv",
    "api_key",
    "password",
    "token",
    "secret",
    "raw_target",
    "targets",
    "predictions",
}
PRIVATE_PATH_MARKERS = ("/home/", "/mnt/")
PROJECT_ROOT_ENV = "VIXANA_PROJECT_ROOT"
RUNTIME_PROJECT_ROOT = Path(__file__).resolve().parents[2]
EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
PHONE_RE = re.compile(r"\b(?:\+?\d{1,3}[-.\s]?)?(?:\(?\d{2,4}\)?[-.\s]?)?\d{3,4}[-.\s]?\d{4}\b")
TOKEN_RE = re.compile(r"\b(?:sk|pk|rk|tok|key)_[A-Za-z0-9_\-]{8,}\b")


def _configured_project_root() -> Path:
    configured = os.environ.get(PROJECT_ROOT_ENV)
    if configured:
        candidate = Path(configured)
        if candidate.is_absolute():
            return candidate.absolute()
    return RUNTIME_PROJECT_ROOT


def _project_root_pattern() -> re.Pattern[str]:
    marker = str(_configured_project_root()).rstrip(os.sep)
    return re.compile(rf"{re.escape(marker)}(?=$|[/\\])")


def _sanitize_string(value: str) -> str:
    text = _project_root_pattern().sub("[REDACTED_PATH]", value)
    for marker in PRIVATE_PATH_MARKERS:
        if marker in text:
            text = text.replace(marker, "[REDACTED_PATH]/")
    text = text.replace("train.csv", "[REDACTED_DATASET]")
    text = text.replace("test.csv", "[REDACTED_DATASET]")
    text = text.replace("submission.csv", "[REDACTED_DATASET]")
    text = EMAIL_RE.sub("[REDACTED_EMAIL]", text)
    text = PHONE_RE.sub("[REDACTED_PHONE]", text)
    text = TOKEN_RE.sub("[REDACTED_TOKEN]", text)
    lower = text.lower()
    if any(key in lower for key in ("api_key", "password", "secret", "token")):
        return "[REDACTED_SECRET]"
    return text


def contains_awareness_privacy_risk(value: Any) -> bool:
    if isinstance(value, dict):
        for key, item in value.items():
            key_text = str(key).lower()
            if key_text in PRIVATE_KEYS:
                return True
            if contains_awareness_privacy_risk(item):
                return True
        return False
    if isinstance(value, (list, tuple, set)):
        return any(contains_awareness_privacy_risk(item) for item in value)
    if isinstance(value, Path):
        return contains_awareness_privacy_risk(str(value))
    if isinstance(value, str):
        lower = value.lower()
        return (
            any(key in lower for key in PRIVATE_KEYS)
            or any(marker in value for marker in PRIVATE_PATH_MARKERS)
            or bool(_project_root_pattern().search(value))
            or bool(EMAIL_RE.search(value))
            or bool(PHONE_RE.search(value))
            or bool(TOKEN_RE.search(value))
        )
    return False


def sanitize_awareness_value(value: Any) -> Any:
    if isinstance(value, dict):
        sanitized: dict[str, Any] = {}
        for key, item in value.items():
            key_text = str(key)
            if key_text.lower() in PRIVATE_KEYS:
                sanitized[key_text] = "[REDACTED]"
            else:
                sanitized[key_text] = sanitize_awareness_value(item)
        return sanitized
    if isinstance(value, list):
        return [sanitize_awareness_value(item) for item in value]
    if isinstance(value, tuple):
        return [sanitize_awareness_value(item) for item in value]
    if isinstance(value, set):
        return [sanitize_awareness_value(item) for item in sorted(value, key=str)]
    if isinstance(value, Path):
        return _sanitize_string(str(value))
    if isinstance(value, str):
        return _sanitize_string(value)
    return value
