import json

import pandas as pd

from backend.brain.collaboration import BrainCollaborationSwarm
from backend.memory.boostables_memory import Boostable
from backend.memory.hybrid_v3_memory import HybridV3Memory
from backend.memory.runtime_memory_bus import MemoryMessage
from backend.runtime.hybrid_v3_capability_pass import run_hybrid_v3_capability_pass
from backend.search.search_engine import SearchEngine as HybridV3SearchEngine


class _FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return {"response": json.dumps(self._payload)}


def test_agent_collaboration_memory_knowledge_tools_and_search_connectivity(monkeypatch, tmp_path):
    calls = []

    def fake_post(url, json=None, timeout=None):
        calls.append({"url": url, "json": json, "timeout": timeout})
        prompt = str((json or {}).get("prompt", ""))
        if "peer-review" in prompt:
            return _FakeResponse(
                {
                    "sherlock_opening": "Dataset is simple tabular.",
                    "aria_critique": "Keep classical baselines first.",
                    "newton_critique": "Stage 3 should stay gated.",
                    "consensus_decision": "Continue V1 first.",
                    "adjustments": [{"type": "prioritize_model", "target": "HistGradientBoosting", "reason": "safe baseline"}],
                    "low_level_data_notes": ["No raw rows required."],
                }
            )
        return _FakeResponse(
            {
                "aria_diagnosis": "Plateau is not proven yet.",
                "sherlock_recommendation": "No unsafe edits.",
                "newton_opinion": "Wait for Stage 3 gate.",
                "low_level_data_edits": [],
                "model_hyperparameter_adjustments": [],
            }
        )

    monkeypatch.setattr("backend.brain.collaboration.requests.post", fake_post)
    monkeypatch.setenv("VIXANA_BRAIN_COLLABORATION_TIMEOUT_SECONDS", "0.5")
    swarm = BrainCollaborationSwarm(model_name="qwen3:4b-q4_K_M")
    peer_review = swarm.run_stage_1_peer_review(
        clues={"task_type_guess": "classification"},
        sherlock_deduction={"task_type": "classification"},
        branch_plan={"steps": [{"action": "train_family"}]},
    )
    stage2_review = swarm.run_stage_2_collaboration(
        cycle_report={"best_score": 0.72},
        trained_models=[{"model_name": "HistGradientBoosting", "score": 0.72}],
        df=pd.DataFrame({"x": [1, 2, 3], "target": [0, 1, 0]}),
        target_col="target",
    )

    assert peer_review["status"] == "completed"
    assert stage2_review["status"] == "completed"
    collaboration_calls = [c for c in calls if (c.get("json") or {}).get("prompt") != "1"]
    assert collaboration_calls and max(call["timeout"] for call in collaboration_calls) <= 0.5

    memory = HybridV3Memory("run_connectivity", tmp_path, obsidian_root=tmp_path / "vault")
    memory.runtime_bus.publish_message(
        MemoryMessage(
            run_id="run_connectivity",
            sender="SherlockAgent",
            receiver="HypothesisOrchestrator",
            message_type="safe_context",
            payload_summary={"task_type": "classification", "profile": "safe aggregate only"},
            artifact_refs=["hybrid_v3_capability_pass_report.json"],
        )
    )
    memory.durable_memory.write_record("agent_messages_summary", {"sender": "SherlockAgent", "receiver": "HypothesisOrchestrator"})
    memory.obsidian.write_run_summary_markdown("run_connectivity", {"lesson": "agents communicate via safe artifacts"})
    memory.boostables.add(
        Boostable(
            boostable_id="boost_missingness",
            name="Missingness indicators",
            problem_signal="missing",
            condition="missingness signal exists",
            recommended_action="boost null-indicator seeds",
            boost_target="missingness",
            boost_amount=0.2,
        )
    )

    assert memory.runtime_bus.read_messages("HypothesisOrchestrator")[0]["sender"] == "SherlockAgent"
    snapshot_path = memory.write_snapshot()
    assert snapshot_path.exists()
    assert memory.boostables.recommendations_for_profile({"signals": ["missing"]})

    df = pd.DataFrame({"category": ["a", "b", "a", "c"], "value": [1, 2, None, 4], "target": [0, 1, 0, 1]})
    report = run_hybrid_v3_capability_pass({"run_id": "run_connectivity", "dataframe": df, "target_col": "target"})

    assert report.tool_registry_audit
    assert report.skills_audit
    assert report.knowledge_base_audit
    assert report.safe_hypothesis_seeds
    assert report.promotion_rule == "BestModelKeeper only"

    safe_search = HybridV3SearchEngine(cache_dir=tmp_path / "search-cache").search(
        "best preprocessing for high cardinality categorical tabular classification"
    )
    blocked_search = HybridV3SearchEngine(cache_dir=tmp_path / "search-cache").search(
        "/home/shady/train.csv raw target values"
    )

    assert safe_search["promotion_allowed"] is False
    assert blocked_search["status"] == "blocked_by_sanitizer"
