from __future__ import annotations

import os
import time
import unittest
from unittest.mock import MagicMock, patch
import pandas as pd
import pytest

from scripts.run_openml_benchmark import (
    compute_fold_budget,
    print_deterministic_agents_warning,
)
from backend.brain.v4.ollama_brain import OllamaBrain


class TestFoldBudgetEnforcement(unittest.TestCase):
    def test_compute_fold_budget_rollover(self):
        """Verify that early-finishing folds increase per-fold budget for subsequent folds."""
        total_time = 3600.0  # 1 hour
        # Fold 0 out of 10
        budget_fold0 = compute_fold_budget(
            remaining_dataset_time=total_time,
            remaining_folds=10,
            reserve_margin_sec=60.0,
        )
        # Expected: (3600 / 10) - 60 = 300s
        assert budget_fold0 == 300.0

        # Suppose fold 0 finished very fast (in 50s). Remaining time is now 3550s for 9 folds.
        budget_fold1 = compute_fold_budget(
            remaining_dataset_time=3550.0,
            remaining_folds=9,
            reserve_margin_sec=60.0,
        )
        # Expected: (3550 / 9) - 60 = 394.44 - 60 = 334.44s
        assert budget_fold1 > budget_fold0
        assert round(budget_fold1, 1) == 334.4

    def test_compute_fold_budget_depletion_and_floor(self):
        """Verify that budget clamps to minimum safety floor when time is depleted."""
        budget_depleted = compute_fold_budget(
            remaining_dataset_time=40.0,
            remaining_folds=2,
            reserve_margin_sec=60.0,
            min_fold_budget_sec=30.0,
        )
        assert budget_depleted == 30.0

    def test_deterministic_agents_warning(self, capsys=None):
        """Verify warning banner is printed loudly when deterministic mode is enabled."""
        import io
        import sys
        buf = io.StringIO()
        with patch.object(sys, "stdout", buf):
            print_deterministic_agents_warning()
        output = buf.getvalue()
        assert "WARNING: --deterministic-agents IS ACTIVE" in output
        assert "INFRASTRUCTURE STRESS / DEBUG MODE ONLY" in output
        assert "NOT SCIENTIFICALLY VALID" in output

    def test_deterministic_agents_mode_bypasses_llm(self):
        """When VIXANA_DETERMINISTIC_AGENTS=1, OllamaBrain returns fallback without network call."""
        brain = OllamaBrain()
        schema = {"choice": "str"}
        with patch.dict(os.environ, {"VIXANA_DETERMINISTIC_AGENTS": "1"}):
            with patch.object(brain, "_call_ollama") as mock_call:
                result = brain.reason(
                    system="sys",
                    prompt="prompt",
                    response_schema=schema,
                )
                assert mock_call.call_count == 0
                assert "choice" in result
