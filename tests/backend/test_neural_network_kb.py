from __future__ import annotations

from backend.knowledge_base.neural_network_kb import should_try_neural_network


def test_neural_gate_blocks_medium_anchor_first_tabular_runs() -> None:
    decision = should_try_neural_network(
        {
            "n_rows": 2781,
            "n_cols": 16,
            "numeric_cols": ["Age", "Height", "Weight"],
            "categorical_cols": ["School", "Position"],
            "high_cardinality_cols": ["School", "Position"],
            "imbalance_ratio": 1.8,
            "gpu_available": False,
        },
        current_best_score=0.7953,
    )

    assert decision["try_nn"] is False
    assert "classical anchor" in decision["reason"]


def test_neural_gate_keeps_large_data_path_available() -> None:
    decision = should_try_neural_network(
        {
            "n_rows": 6200,
            "n_cols": 28,
            "numeric_cols": [f"n{i}" for i in range(14)],
            "categorical_cols": [f"c{i}" for i in range(8)],
            "high_cardinality_cols": ["c0", "c1"],
            "imbalance_ratio": 1.2,
            "gpu_available": True,
        },
        current_best_score=0.61,
    )

    assert decision["try_nn"] is True
    assert decision["n_trials"] <= 16
    assert decision["timeout_seconds"] <= 360
