import pytest

from backend.memory.boostables_memory import Boostable, BoostablesMemory
from backend.memory.hybrid_v3_memory import HybridV3Memory
from backend.memory.obsidian_memory_bridge import write_run_summary_markdown
from backend.memory.runtime_memory_bus import MemoryMessage, RuntimeMemoryBus


def test_runtime_memory_bus_local_fallback_and_privacy(tmp_path, monkeypatch):
    monkeypatch.delenv("VIXANA_REDIS_ENABLED", raising=False)
    bus = RuntimeMemoryBus("run_mem", fallback_dir=tmp_path)
    bus.publish_message(MemoryMessage(run_id="run_mem", sender="a", receiver="b", message_type="note", payload_summary={"status": "ok"}))

    assert bus.read_messages("b")[0]["sender"] == "a"
    assert bus.snapshot().backend == "local_json"
    with pytest.raises(ValueError):
        bus.write_state("token", "secret")


def test_hybrid_memory_snapshot_and_obsidian_writer(tmp_path, monkeypatch):
    monkeypatch.delenv("VIXANA_POSTGRES_ENABLED", raising=False)
    memory = HybridV3Memory("run_mem", tmp_path, obsidian_root=tmp_path / "vault")
    path = memory.write_snapshot()
    note = write_run_summary_markdown("run_mem", {"result": "ok"}, tmp_path / "vault")

    assert path.exists()
    assert note.path.endswith(".md")


def test_boostables_change_priority_not_scores(tmp_path):
    memory = BoostablesMemory(tmp_path / "boostables.json")
    memory.add(
        Boostable(
            boostable_id="b1",
            name="Missingness",
            problem_signal="missing",
            condition="missingness matters",
            recommended_action="add null indicators",
            boost_target="missingness",
            boost_amount=0.2,
        )
    )
    boosted = memory.apply_priority_boosts([{"hypothesis_type": "missingness", "priority": 0.4, "score": 0.1}])

    assert boosted[0]["priority"] == 0.6000000000000001
    assert boosted[0]["score"] == 0.1
    assert boosted[0]["promotion_allowed"] is False
