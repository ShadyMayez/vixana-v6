from pathlib import Path

from backend.awareness.awareness_sanitizer import (
    contains_awareness_privacy_risk,
    sanitize_awareness_value,
)


def test_sanitizer_redacts_private_content() -> None:
    payload = {
        "raw_rows": [{"x": 1}],
        "path": "/home/shady/Vixana/test/train.csv",
        "email": "user@example.com",
        "token_text": "sk_secret_1234567890",
    }
    sanitized = sanitize_awareness_value(payload)
    assert sanitized["raw_rows"] == "[REDACTED]"
    assert "[REDACTED_PATH]" in sanitized["path"]
    assert "[REDACTED_EMAIL]" == sanitized["email"]
    assert sanitized["token_text"] == "[REDACTED_SECRET]"


def test_sanitizer_redacts_configured_project_root_at_any_location(
    tmp_path: Path,
    monkeypatch,
) -> None:
    configured_root = tmp_path / "relocated-project"
    monkeypatch.setenv("VIXANA_PROJECT_ROOT", str(configured_root))

    sanitized = sanitize_awareness_value(
        {"path": str(configured_root / "backend/outputs/trace.jsonl")}
    )

    assert sanitized["path"] == "[REDACTED_PATH]/backend/outputs/trace.jsonl"
    assert str(configured_root) not in sanitized["path"]


def test_privacy_risk_detection_flags_sensitive_values() -> None:
    assert contains_awareness_privacy_risk({"raw_predictions": [0.1, 0.9]}) is True
    assert contains_awareness_privacy_risk("email me at test@example.com") is True
    assert contains_awareness_privacy_risk({"summary": "safe aggregate only"}) is False
