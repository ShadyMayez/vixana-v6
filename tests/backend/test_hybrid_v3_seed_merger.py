import json

from backend.runtime.hybrid_v3_hypothesis_seed_merger import merge_hybrid_v3_hypothesis_seeds


def test_seed_merger_dedupes_and_writes_safe_runtime_candidates(tmp_path):
    path = tmp_path / "hybrid_v3_seeded_hypotheses.json"
    payload = merge_hybrid_v3_hypothesis_seeds(
        brain_v2_capability_hypotheses=[
            {"id": "a", "source": "cap", "model": "HistGradientBoosting", "preprocessor": "auto", "priority": 0.7, "reason": "safe"},
            {"id": "a", "source": "cap", "model": "HistGradientBoosting", "preprocessor": "auto", "priority": 0.7, "reason": "safe"},
        ],
        artifact_path=path,
    )

    assert payload["seed_count"] == 1
    assert payload["v1_runtime_candidates"][0]["model"] == "HistGradientBoosting"
    assert json.loads(path.read_text(encoding="utf-8"))["promotion_rule"] == "BestModelKeeper only"

