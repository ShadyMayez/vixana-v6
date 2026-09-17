from pathlib import Path

from backend.awareness.awareness_memory import AwarenessMemory
from backend.awareness.schemas import AwarenessMemorySnapshot


def test_awareness_memory_json_fallback_roundtrip(tmp_path: Path) -> None:
    memory = AwarenessMemory(tmp_path)
    memory.write_governor_decision({"decision": "exploit_anchor"})
    memory.write_agent_decision({"agent_name": "StrategistAgent", "decision": "allow"})
    snapshot = AwarenessMemorySnapshot(run_id="run1", latest_decision={"decision": "exploit_anchor"})
    memory.write_awareness_snapshot(snapshot)
    assert memory.read_governor_decision()["decision"] == "exploit_anchor"
    assert memory.read_agent_decisions()[0]["decision"] == "allow"
    assert memory.read_latest_awareness_snapshot()["run_id"] == "run1"
