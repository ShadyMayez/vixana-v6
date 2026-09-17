"""Direct composition tests for terminal evaluation transaction keys."""

import pytest

from backend.brain.v5.terminal_eval_contracts import (
    TerminalEvalRequest,
    UnsupportedTerminalEvalEventTypeError,
)


def make_request(**overrides: str) -> TerminalEvalRequest:
    values = {
        "candidate_artifact_digest": "candidate-a",
        "manifest_digest": "manifest-a",
        "benchmark_protocol_digest": "protocol-a",
        "study_digest": "study-a",
        "event_type": "TERMINAL_EVAL",
    }
    values.update(overrides)
    return TerminalEvalRequest(**values)


def test_request_key_changes_when_only_event_type_changes():
    assert "event_type" in TerminalEvalRequest.__dataclass_fields__
    terminal_key = make_request(event_type="TERMINAL_EVAL").compute_request_key()
    confirmation_key = make_request(
        event_type="CONFIRMATION_EVAL"
    ).compute_request_key()

    assert terminal_key != confirmation_key


def test_request_key_changes_when_only_study_digest_changes():
    assert "study_digest" in TerminalEvalRequest.__dataclass_fields__
    first_key = make_request(study_digest="study-a").compute_request_key()
    second_key = make_request(study_digest="study-b").compute_request_key()

    assert first_key != second_key


def test_request_key_is_deterministic_for_identical_inputs():
    assert make_request().compute_request_key() == make_request().compute_request_key()


def test_request_key_preserves_evaluator_protocol_version_behavior():
    baseline_key = make_request().compute_request_key()
    different_version_key = TerminalEvalRequest(
        candidate_artifact_digest="candidate-a",
        manifest_digest="manifest-a",
        benchmark_protocol_digest="protocol-a",
        study_digest="study-a",
        event_type="TERMINAL_EVAL",
        evaluator_protocol_version="2.0",
    ).compute_request_key()

    assert different_version_key == baseline_key


def test_request_rejects_unrecognised_event_type_fail_closed():
    with pytest.raises(
        UnsupportedTerminalEvalEventTypeError,
        match="Unsupported terminal evaluation event type",
    ):
        make_request(event_type="UNRECOGNISED_EVENT")


@pytest.mark.parametrize(
    ("field", "changed_value"),
    [
        ("candidate_artifact_digest", "candidate-b"),
        ("manifest_digest", "manifest-b"),
        ("benchmark_protocol_digest", "protocol-b"),
    ],
)
def test_request_key_keeps_each_existing_digest(field: str, changed_value: str):
    baseline_key = make_request().compute_request_key()
    changed_key = make_request(**{field: changed_value}).compute_request_key()

    assert changed_key != baseline_key
