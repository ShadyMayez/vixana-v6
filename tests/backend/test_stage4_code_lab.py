"""
test_stage4_code_lab.py — Unit tests for Stage4CodeLab and candidate tree search.
"""

from __future__ import annotations

import pandas as pd
from backend.brain.v5.code_candidate_schema import CodeFeatureCandidate
from backend.brain.v5.stage4_code_lab import Stage4CodeLab


class DummyBrain:
    def __init__(self) -> None:
        self.call_count = 0

    def reason(self, *, system, prompt, response_schema=None, **kwargs):
        self.call_count += 1
        return {
            "feature_name": f"test_ratio_{self.call_count}",
            "code_body": "def custom_feature(df):\n    return df.iloc[:, 0] * 2.0",
            "rationale": "Simple scalar multiplier test feature",
        }


class DummyLedger:
    def __init__(self) -> None:
        self.entries = []

    def add(self, item) -> None:
        self.entries.append(item)


def test_stage4_code_lab_node_selection_defaults_to_highest_verified() -> None:
    brain = DummyBrain()
    ledger = DummyLedger()
    lab = Stage4CodeLab(brain, ledger, config={"stage4_node_budget": 3})

    node_root = CodeFeatureCandidate(
        node_id="root", parent_node_id=None, feature_name="base",
        code_body="", status="verified", sandbox_execution_score=0.70
    )
    node_1 = CodeFeatureCandidate(
        node_id="n1", parent_node_id="root", feature_name="feat1",
        code_body="", status="verified", sandbox_execution_score=0.75
    )
    node_2 = CodeFeatureCandidate(
        node_id="n2", parent_node_id="root", feature_name="feat2",
        code_body="", status="verified", sandbox_execution_score=0.72
    )

    tree = [node_root, node_1, node_2]
    selected = lab._select_next_node_to_expand(tree)

    assert selected.node_id == "n1"
    assert selected.sandbox_execution_score == 0.75


def test_stage4_code_lab_runs_tree_search_within_budget() -> None:
    brain = DummyBrain()
    ledger = DummyLedger()
    lab = Stage4CodeLab(brain, ledger, config={"stage4_node_budget": 3})

    df = pd.DataFrame({
        "x1": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0] * 3,
        "x2": [10.0, 9.0, 8.0, 7.0, 6.0, 5.0, 4.0, 3.0, 2.0, 1.0] * 3,
        "target": [0, 1, 0, 1, 0, 1, 0, 1, 0, 1] * 3,
    })

    df_out, best_cand = lab.run(df, target_col="target")

    # Should run 3 iterations (budget=3)
    assert brain.call_count == 3
    assert isinstance(df_out, pd.DataFrame)
