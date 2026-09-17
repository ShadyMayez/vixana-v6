from __future__ import annotations

import pytest
import requests

from backend.brain.v4 import ollama_brain
from backend.brain.v4.ollama_brain import (
    OllamaBrain,
    STRUCTURED_RAW_RESPONSE_SAMPLE_LIMIT,
    StructuredFailureCategory,
)
from backend.llm import shared_ollama


class _Response:
    def __init__(self, text: str) -> None:
        self.text = text
        self.metadata = {"selected_model": "instrument-test", "elapsed_seconds": 0.0}


class _ClientResponse:
    def __init__(self, url: str, *, status_code: int, payload: dict[str, object], text: str) -> None:
        self.url = url
        self.status_code = status_code
        self._payload = payload
        self.text = text
        self.request = requests.Request("POST", url).prepare()

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(
                f"{self.status_code} Client Error for url: {self.url}",
                response=self,
            )

    def json(self) -> dict[str, object]:
        return self._payload


@pytest.fixture(autouse=True)
def _isolate_ollama_globals(monkeypatch: pytest.MonkeyPatch) -> None:
    ollama_brain.UNAVAILABLE_MODELS.clear()
    monkeypatch.setattr(ollama_brain, "LAST_ACTIVE_MODEL", "")
    monkeypatch.setattr(ollama_brain, "MAX_RETRIES", 0)
    monkeypatch.setattr(ollama_brain, "evict_ollama_model", lambda *args, **kwargs: True)


def _brain(model_name: str = "instrument-test") -> OllamaBrain:
    return OllamaBrain(model_name=model_name, fallback_model=model_name)


def _structured_reason(brain: OllamaBrain) -> dict[str, object]:
    return brain.reason(
        system="Return JSON.",
        prompt="Return a result.",
        response_schema={"result": "str"},
    )


def _drive_schema_response(
    monkeypatch: pytest.MonkeyPatch,
    raw_response: str,
    model_name: str = "schema-boundary",
) -> tuple[dict[str, object], dict[str, object], OllamaBrain]:
    brain = _brain(model_name)
    monkeypatch.setattr(
        brain.client,
        "generate_text",
        lambda **kwargs: _Response(raw_response),
    )
    return _structured_reason(brain), brain.stats(), brain


def _http_error(status_code: int, url: str) -> requests.HTTPError:
    response = requests.Response()
    response.status_code = status_code
    response.url = url
    response.request = requests.Request("POST", url).prepare()
    return requests.HTTPError(f"{status_code} Client Error", response=response)


def _record_for_failure(
    monkeypatch: pytest.MonkeyPatch,
    failure: Exception | None,
    model_name: str = "instrument-test",
) -> dict[str, object]:
    brain = _brain(model_name)
    if failure is None:
        monkeypatch.setattr(
            brain.client,
            "generate_text",
            lambda **kwargs: _Response("this response is not JSON"),
        )
    else:
        def raise_failure(**kwargs: object) -> None:  # noqa: ARG001
            raise failure

        monkeypatch.setattr(brain, "_call_ollama", raise_failure)

    _structured_reason(brain)
    return brain.stats()["structured_failure_attempts"][0]


def test_structured_failure_categories_discriminate_four_failure_modes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    records = [
        _record_for_failure(monkeypatch, requests.ConnectionError("connection refused"), "unreachable"),
        _record_for_failure(monkeypatch, _http_error(404, "http://localhost:11434/api/generate"), "missing"),
        _record_for_failure(monkeypatch, requests.Timeout("request timed out"), "timed-out"),
        _record_for_failure(monkeypatch, None, "unparseable"),
    ]

    categories = [record["category"] for record in records]
    assert categories == [
        StructuredFailureCategory.TRANSPORT_UNREACHABLE.value,
        StructuredFailureCategory.MODEL_NOT_FOUND.value,
        StructuredFailureCategory.TIMEOUT.value,
        StructuredFailureCategory.RESPONSE_UNPARSEABLE.value,
    ]
    assert len(set(categories)) == 4
    for record, model_name in zip(records, ["unreachable", "missing", "timed-out", "unparseable"]):
        assert record["model"] == model_name
        assert record["attempt_index"] == 0
        assert record["exception_type"]
        assert record["message"]


def test_unparseable_and_schema_invalid_responses_are_distinguishable_from_records_alone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    unparseable = _record_for_failure(monkeypatch, None)
    _, schema_stats, _ = _drive_schema_response(monkeypatch, '{"result":7}')
    schema_invalid = schema_stats["structured_failure_attempts"][0]

    assert unparseable["category"] == StructuredFailureCategory.RESPONSE_UNPARSEABLE.value
    assert schema_invalid["category"] == StructuredFailureCategory.SCHEMA_INVALID.value
    assert unparseable["category"] != schema_invalid["category"]


def _drive_client_format_rejection(
    monkeypatch: pytest.MonkeyPatch,
    model_name: str = "format-boundary",
) -> tuple[dict[str, object], dict[str, object], list[str], OllamaBrain]:
    brain = _brain(model_name)
    posted_urls: list[str] = []

    monkeypatch.setattr(shared_ollama, "get_available_ollama_models", lambda *args, **kwargs: [model_name])
    monkeypatch.setattr(shared_ollama, "_ensure_model_warm", lambda *args, **kwargs: None)

    def fake_post(url: str, **kwargs: object) -> _ClientResponse:  # noqa: ARG001
        posted_urls.append(url)
        if url.endswith("/api/chat"):
            return _ClientResponse(
                url,
                status_code=400,
                payload={"error": "format parameter unsupported"},
                text='{"error":"format parameter unsupported"}',
            )
        return _ClientResponse(
            url,
            status_code=200,
            payload={"response": '{"result":"generate fallback"}'},
            text='{"response":"{\\"result\\":\\"generate fallback\\"}"}',
        )

    monkeypatch.setattr(shared_ollama.requests, "post", fake_post)

    return _structured_reason(brain), brain.stats(), posted_urls, brain


def _drive_client_schema_attempt_unreachable(
    monkeypatch: pytest.MonkeyPatch,
    model_name: str = "schema-attempt-unreachable",
) -> tuple[dict[str, object], dict[str, object], list[str]]:
    brain = _brain(model_name)
    posted_urls: list[str] = []

    monkeypatch.setattr(shared_ollama, "get_available_ollama_models", lambda *args, **kwargs: [model_name])
    monkeypatch.setattr(shared_ollama, "_ensure_model_warm", lambda *args, **kwargs: None)

    def fake_post(url: str, **kwargs: object) -> _ClientResponse:  # noqa: ARG001
        posted_urls.append(url)
        if url.endswith("/api/chat"):
            raise requests.ConnectionError("Network is unreachable")
        return _ClientResponse(
            url,
            status_code=200,
            payload={"response": '{"result":"generate fallback"}'},
            text='{"response":"{\\"result\\":\\"generate fallback\\"}"}',
        )

    monkeypatch.setattr(shared_ollama.requests, "post", fake_post)
    return _structured_reason(brain), brain.stats(), posted_urls


def test_client_schema_attempt_transport_failure_is_not_format_rejection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    result, stats, posted_urls = _drive_client_schema_attempt_unreachable(monkeypatch)

    assert result == {"result": "generate fallback"}
    assert posted_urls == [
        "http://127.0.0.1:11434/api/chat",
        "http://127.0.0.1:11434/api/generate",
    ]
    categories = [record["category"] for record in stats["structured_failure_attempts"]]
    assert StructuredFailureCategory.FORMAT_UNSUPPORTED.value not in categories
    assert categories == [StructuredFailureCategory.TRANSPORT_UNREACHABLE.value]


def test_client_ambiguous_schema_rejection_is_unknown_not_format_unsupported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    brain = _brain("ambiguous-schema-rejection")
    posted_urls: list[str] = []

    monkeypatch.setattr(shared_ollama, "get_available_ollama_models", lambda *args, **kwargs: [brain.model_name])
    monkeypatch.setattr(shared_ollama, "_ensure_model_warm", lambda *args, **kwargs: None)

    def fake_post(url: str, **kwargs: object) -> _ClientResponse:  # noqa: ARG001
        posted_urls.append(url)
        if url.endswith("/api/chat"):
            return _ClientResponse(
                url,
                status_code=400,
                payload={"error": "request rejected"},
                text='{"error":"request rejected"}',
            )
        return _ClientResponse(
            url,
            status_code=200,
            payload={"response": '{"result":"generate fallback"}'},
            text='{"response":"{\\"result\\":\\"generate fallback\\"}"}',
        )

    monkeypatch.setattr(shared_ollama.requests, "post", fake_post)

    assert _structured_reason(brain) == {"result": "generate fallback"}
    assert posted_urls == [
        "http://127.0.0.1:11434/api/chat",
        "http://127.0.0.1:11434/api/generate",
    ]
    assert brain.stats()["structured_failure_attempts"][0]["category"] == StructuredFailureCategory.UNKNOWN.value


def test_client_swallowed_format_rejection_surfaces_at_brain_boundary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    result, stats, posted_urls, brain = _drive_client_format_rejection(monkeypatch)

    assert result == {"result": "generate fallback"}
    assert posted_urls == [
        "http://127.0.0.1:11434/api/chat",
        "http://127.0.0.1:11434/api/generate",
    ]
    assert stats["structured_failure_attempts"] == [{
        "model": "format-boundary",
        "attempt_index": 0,
        "category": StructuredFailureCategory.FORMAT_UNSUPPORTED.value,
        "exception_type": "HTTPError",
        "message": "400 Client Error for url: http://127.0.0.1:11434/api/chat",
    }]
    assert stats["structured_raw_response_samples"] == []
    assert stats["structured_format_rejection_samples"] == ['{"error":"format parameter unsupported"}']
    assert brain.structured_circuit_open is False


def _drive_client_unparseable_response(
    monkeypatch: pytest.MonkeyPatch,
    model_name: str = "unparseable-boundary",
) -> tuple[dict[str, object], dict[str, object], list[str]]:
    brain = _brain(model_name)
    posted_urls: list[str] = []

    monkeypatch.setattr(shared_ollama, "get_available_ollama_models", lambda *args, **kwargs: [model_name])
    monkeypatch.setattr(shared_ollama, "_ensure_model_warm", lambda *args, **kwargs: None)

    def fake_post(url: str, **kwargs: object) -> _ClientResponse:  # noqa: ARG001
        posted_urls.append(url)
        if url.endswith("/api/chat"):
            return _ClientResponse(
                url,
                status_code=200,
                payload={"message": {"content": "not JSON from chat"}},
                text='{"message":{"content":"not JSON from chat"}}',
            )
        return _ClientResponse(
            url,
            status_code=200,
            payload={"response": "not JSON from generate"},
            text='{"response":"not JSON from generate"}',
        )

    monkeypatch.setattr(shared_ollama.requests, "post", fake_post)
    return _structured_reason(brain), brain.stats(), posted_urls


def test_client_unparseable_response_surfaces_at_brain_boundary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    result, stats, posted_urls = _drive_client_unparseable_response(monkeypatch)

    assert result["fallback"] is True
    assert posted_urls == [
        "http://127.0.0.1:11434/api/chat",
        "http://127.0.0.1:11434/api/generate",
    ]
    assert stats["structured_failure_attempts"][0]["category"] == StructuredFailureCategory.RESPONSE_UNPARSEABLE.value
    assert stats["structured_raw_response_samples"] == ["not JSON from generate"]


@pytest.mark.parametrize(
    "raw_response",
    [
        '{"result":7}',
        'Model preface: {"result":7} trailing text',
    ],
    ids=["full-json", "balanced-fallback"],
)
def test_parsed_schema_invalid_response_is_observed_but_returned_unchanged(
    monkeypatch: pytest.MonkeyPatch,
    raw_response: str,
) -> None:
    result, stats, brain = _drive_schema_response(monkeypatch, raw_response)

    assert result == {"result": 7}
    assert brain.structured_circuit_open is False
    assert stats["structured_failure_attempts"] == [{
        "model": "schema-boundary",
        "attempt_index": 0,
        "category": StructuredFailureCategory.SCHEMA_INVALID.value,
        "exception_type": "ValidationError",
        "message": "$.result: 7 is not of type 'string'",
    }]
    assert stats["structured_schema_invalid_samples"] == [raw_response]
    assert stats["structured_raw_response_samples"] == []


def test_schema_valid_response_is_not_classified_as_schema_invalid(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    result, stats, brain = _drive_schema_response(monkeypatch, '{"result":"valid"}')

    assert result == {"result": "valid"}
    assert brain.structured_circuit_open is False
    assert stats["structured_failure_attempts"] == []
    assert stats["structured_schema_invalid_samples"] == []


def test_every_structured_failure_category_has_a_reachable_emit_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    observed = {
        _record_for_failure(monkeypatch, requests.ConnectionError("connection refused"), "reach-unreachable")["category"],
        _record_for_failure(monkeypatch, _http_error(404, "http://localhost:11434/api/generate"), "reach-missing")["category"],
        _record_for_failure(monkeypatch, requests.Timeout("request timed out"), "reach-timeout")["category"],
        _record_for_failure(monkeypatch, RuntimeError("unmapped failure"), "reach-unknown")["category"],
    }
    _, format_stats, _, _ = _drive_client_format_rejection(monkeypatch, "reach-format")
    observed.add(format_stats["structured_failure_attempts"][0]["category"])
    _, unparseable_stats, _ = _drive_client_unparseable_response(monkeypatch, "reach-unparseable")
    observed.add(unparseable_stats["structured_failure_attempts"][0]["category"])
    _, schema_invalid_stats, _ = _drive_schema_response(
        monkeypatch,
        '{"result":7}',
        "reach-schema-invalid",
    )
    observed.add(schema_invalid_stats["structured_failure_attempts"][0]["category"])

    assert observed == {category.value for category in StructuredFailureCategory}


def test_unparseable_raw_samples_are_retained_and_capped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    brain = _brain()
    calls = {"count": 0}

    def non_json_response(**kwargs: object) -> _Response:  # noqa: ARG001
        calls["count"] += 1
        return _Response(f"raw-invalid-response-{calls['count']}")

    monkeypatch.setattr(brain.client, "generate_text", non_json_response)

    for _ in range(STRUCTURED_RAW_RESPONSE_SAMPLE_LIMIT + 2):
        _structured_reason(brain)
        brain.structured_circuit_open = False

    samples = brain.stats()["structured_raw_response_samples"]
    assert samples == [
        f"raw-invalid-response-{index}"
        for index in range(3, STRUCTURED_RAW_RESPONSE_SAMPLE_LIMIT + 3)
    ]
    assert len(samples) == STRUCTURED_RAW_RESPONSE_SAMPLE_LIMIT


def test_schema_invalid_raw_samples_are_retained_capped_and_isolated_from_parse_samples(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    brain = _brain()
    raw_responses = ["not JSON"] + [f'{{"result":{index}}}' for index in range(
        STRUCTURED_RAW_RESPONSE_SAMPLE_LIMIT + 2
    )]

    def response_sequence(**kwargs: object) -> _Response:  # noqa: ARG001
        return _Response(raw_responses.pop(0))

    monkeypatch.setattr(brain.client, "generate_text", response_sequence)

    _structured_reason(brain)
    brain.structured_circuit_open = False
    for _ in range(STRUCTURED_RAW_RESPONSE_SAMPLE_LIMIT + 2):
        _structured_reason(brain)

    stats = brain.stats()
    assert stats["structured_raw_response_samples"] == ["not JSON"]
    assert stats["structured_schema_invalid_samples"] == [
        f'{{"result":{index}}}'
        for index in range(2, STRUCTURED_RAW_RESPONSE_SAMPLE_LIMIT + 2)
    ]
    assert len(stats["structured_schema_invalid_samples"]) == STRUCTURED_RAW_RESPONSE_SAMPLE_LIMIT


def test_unknown_is_reachable_but_not_the_default_category(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    unknown = _record_for_failure(monkeypatch, RuntimeError("unmapped failure"))
    mapped = _record_for_failure(monkeypatch, requests.ConnectionError("connection refused"))

    assert unknown["category"] == StructuredFailureCategory.UNKNOWN.value
    assert mapped["category"] == StructuredFailureCategory.TRANSPORT_UNREACHABLE.value
    assert mapped["category"] != StructuredFailureCategory.UNKNOWN.value


def test_structured_failure_still_opens_circuit_and_returns_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    brain = _brain()
    calls = {"count": 0}

    def unreachable(**kwargs: object) -> None:  # noqa: ARG001
        calls["count"] += 1
        raise requests.ConnectionError("connection refused")

    monkeypatch.setattr(brain, "_call_ollama", unreachable)

    first = _structured_reason(brain)
    calls_after_first = calls["count"]
    second = _structured_reason(brain)

    assert first["fallback"] is True
    assert first["structured_circuit_open"] is True
    assert brain.structured_circuit_open is True
    assert brain.structured_failure_count == 1
    assert second["fallback"] is True
    assert second["error"] == "structured_llm_circuit_open"
    assert calls["count"] == calls_after_first
