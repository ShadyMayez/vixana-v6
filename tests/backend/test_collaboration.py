from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

import pandas as pd

from backend.brain.collaboration import BrainCollaborationSwarm, apply_low_level_data_edits, extract_json


class TestCollaboration(unittest.TestCase):
    def test_extract_json_with_thought_tags(self) -> None:
        raw_output = (
            "<thought>\n"
            "We should drop the redundant column and scale numerical ones.\n"
            "</thought>\n"
            "{\n"
            '  "sherlock_recommendation": "Drop id column",\n'
            '  "low_level_data_edits": [\n'
            '     {"action": "drop_column", "column": "id", "reason": "redundant"}\n'
            "  ]\n"
            "}"
        )
        parsed = extract_json(raw_output)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed.get("sherlock_recommendation"), "Drop id column")
        self.assertEqual(len(parsed.get("low_level_data_edits", [])), 1)

    def test_apply_low_level_data_edits(self) -> None:
        df = pd.DataFrame(
            {
                "id": [1, 2, 3],
                "income": [10.0, 100.0, 1000.0],
                "age": [20.0, None, 40.0],
                "target": [0, 1, 0],
            }
        )

        edits = [
            {"action": "drop_column", "column": "id", "reason": "redundant ID"},
            {"action": "scale_column", "column": "income", "parameter": "log1p", "reason": "skewed"},
            {"action": "fill_missing", "column": "age", "parameter": "median", "reason": "missing age"},
        ]

        modified_df, logs = apply_low_level_data_edits(df, edits, "target")

        # Assert column drop
        self.assertNotIn("id", modified_df.columns)
        # Assert scale
        import numpy as np
        self.assertAlmostEqual(modified_df.loc[0, "income"], np.log1p(10.0))
        # Assert fill missing (median of [20.0, 40.0] is 30.0)
        self.assertEqual(modified_df.loc[1, "age"], 30.0)
        # Assert target column not modified or dropped
        self.assertIn("target", modified_df.columns)
        # Assert number of logs
        self.assertEqual(len(logs), 3)

    def test_apply_low_level_data_edits_negative_scaling(self) -> None:
        df = pd.DataFrame(
            {
                "negative_col": [-10.0, 0.0, 10.0],
                "target": [0, 1, 0],
            }
        )
        edits = [
            {"action": "scale_column", "column": "negative_col", "parameter": "log1p", "reason": "negative values"},
        ]
        modified_df, logs = apply_low_level_data_edits(df, edits, "target")
        import numpy as np
        self.assertAlmostEqual(modified_df.loc[0, "negative_col"], np.log1p(0.0))
        self.assertAlmostEqual(modified_df.loc[1, "negative_col"], np.log1p(10.0))
        self.assertAlmostEqual(modified_df.loc[2, "negative_col"], np.log1p(20.0))

    @patch("requests.post")
    def test_stage_1_peer_review_success(self, mock_post: MagicMock) -> None:
        mock_response = MagicMock()
        mock_response.json.return_value = {
            "response": (
                "{\n"
                '  "sherlock_opening": "Test",\n'
                '  "aria_critique": "Test",\n'
                '  "newton_critique": "Test",\n'
                '  "consensus_decision": "Test",\n'
                '  "adjustments": [],\n'
                '  "low_level_data_notes": []\n'
                "}"
            )
        }
        mock_response.raise_for_status = MagicMock()
        mock_post.return_value = mock_response

        swarm = BrainCollaborationSwarm(model_name="deepseek-r1:14b")
        report = swarm.run_stage_1_peer_review(
            clues={},
            sherlock_deduction={},
            branch_plan={},
        )
        self.assertEqual(report.get("status"), "completed")
        self.assertEqual(report.get("sherlock_opening"), "Test")

    @patch("requests.post")
    def test_stage_2_collaboration_success(self, mock_post: MagicMock) -> None:
        mock_response = MagicMock()
        mock_response.json.return_value = {
            "response": (
                "{\n"
                '  "aria_diagnosis": "Test",\n'
                '  "sherlock_recommendation": "Test",\n'
                '  "newton_opinion": "Test",\n'
                '  "low_level_data_edits": [],\n'
                '  "model_hyperparameter_adjustments": []\n'
                "}"
            )
        }
        mock_response.raise_for_status = MagicMock()
        mock_post.return_value = mock_response

        swarm = BrainCollaborationSwarm(model_name="deepseek-r1:14b")
        df = pd.DataFrame({"col": [1, 2], "target": [0, 1]})
        report = swarm.run_stage_2_collaboration(
            cycle_report={},
            trained_models=[],
            df=df,
            target_col="target",
        )
        self.assertEqual(report.get("status"), "completed")
        self.assertEqual(report.get("aria_diagnosis"), "Test")

    @patch("requests.post")
    def test_stage_2_collaboration_categorical_target(self, mock_post: MagicMock) -> None:
        mock_response = MagicMock()
        mock_response.json.return_value = {
            "response": (
                "{\n"
                '  "aria_diagnosis": "Test",\n'
                '  "sherlock_recommendation": "Test",\n'
                '  "newton_opinion": "Test",\n'
                '  "low_level_data_edits": [],\n'
                '  "model_hyperparameter_adjustments": []\n'
                "}"
            )
        }
        mock_response.raise_for_status = MagicMock()
        mock_post.return_value = mock_response

        swarm = BrainCollaborationSwarm(model_name="deepseek-r1:14b")
        df = pd.DataFrame({
            "col1": [1.0, 2.0, 3.0],
            "col2": [5.0, 6.0, 7.0],
            "target": ["no", "yes", "no"]
        })
        report = swarm.run_stage_2_collaboration(
            cycle_report={},
            trained_models=[],
            df=df,
            target_col="target",
        )
        self.assertEqual(report.get("status"), "completed")
        self.assertEqual(report.get("aria_diagnosis"), "Test")
