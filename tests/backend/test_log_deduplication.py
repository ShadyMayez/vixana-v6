import pytest
from backend.main import push_message, RUNS

def test_push_message_consecutive_deduplication():
    """Verify that push_message ignores identical consecutive agent messages."""
    run_id = "test_dedup_run"
    RUNS[run_id] = {
        "run_id": run_id,
        "started_at": 1700000000,
        "agent_messages": [],
        "node_output": {},
    }

    # First push
    push_message(run_id, "SherlockLead", "Analyzing dataset properties...")
    assert len(RUNS[run_id]["agent_messages"]) == 1
    assert RUNS[run_id]["agent_messages"][0] == "SherlockLead: Analyzing dataset properties..."

    # Duplicate push
    push_message(run_id, "SherlockLead", "Analyzing dataset properties...")
    assert len(RUNS[run_id]["agent_messages"]) == 1  # Should not increase!

    # Different message push
    push_message(run_id, "SherlockLead", "Found class imbalance.")
    assert len(RUNS[run_id]["agent_messages"]) == 2
    assert RUNS[run_id]["agent_messages"][1] == "SherlockLead: Found class imbalance."
