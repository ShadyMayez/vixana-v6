import logging
import pytest
from unittest.mock import MagicMock
from backend.brain.v5.god_supervisor import GodSupervisor

def test_god_supervisor_search_status_distinction(caplog):
    """Verify that GodSupervisor logs explicit provider status/warnings for missing_token vs genuine zero results."""
    supervisor = GodSupervisor()

    # Case 1: Genuine zero results from a working search engine
    mock_engine_zero = MagicMock()
    mock_engine_zero.search.return_value = {
        "status": "ok",
        "search_summary_cards": [],
        "warnings": [],
    }

    with caplog.at_level(logging.INFO):
        caplog.clear()
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr("backend.search.search_engine.SearchEngine", lambda: mock_engine_zero)
            res = supervisor.request_search("query1", "context1")
            assert res["status"] == "ok"
            assert "0 results found" in caplog.text

    # Case 2: Provider error / missing API key
    mock_engine_error = MagicMock()
    mock_engine_error.search.return_value = {
        "status": "missing_token",
        "search_summary_cards": [],
        "warnings": ["APIFY_API_TOKEN is not configured"],
    }

    with caplog.at_level(logging.INFO):
        caplog.clear()
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr("backend.search.search_engine.SearchEngine", lambda: mock_engine_error)
            res = supervisor.request_search("query2", "context2")
            assert res["status"] == "missing_token"
            assert "provider status='missing_token'" in caplog.text
            assert "APIFY_API_TOKEN is not configured" in caplog.text
