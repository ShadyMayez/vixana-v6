import os
import sys
import unittest
import pandas as pd
import numpy as np
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend.brain.v5.stage1_data_council import Stage1DataCouncil
from backend.brain.v5.data_transforms import DataTransformExecutor
from backend.hypothesis.hypothesis_ledger import HypothesisLedger


class MockBrain:
    def reset_circuit_breaker(self):
        pass

    def reason(self, system: str = "", prompt: str = "", **kwargs) -> str:
        return '{"analysis": "clean"}'


class TestGeneralAgentAutonomy(unittest.TestCase):
    """Test suite for General-Purpose Autonomous Vixana Architecture."""

    def test_zero_hardcoded_domain_columns(self):
        """Verify core stage files contain zero hardcoded dataset-specific column names."""
        stage1_file = (Path(__file__).resolve().parents[2] / "backend/brain/v5/stage1_data_council.py").read_text(encoding="utf-8")
        transforms_file = (Path(__file__).resolve().parents[2] / "backend/brain/v5/data_transforms.py").read_text(encoding="utf-8")

        banned_hardcodes = [
            "Sprint_40yd",
            "Speed_Score",
            "Broad_Jump",
            "Explosiveness_Power",
            "is_power5_school",
            "alabama",
            "ohio st"
        ]

        for word in banned_hardcodes:
            self.assertNotIn(word, stage1_file, f"Found hardcoded domain string '{word}' in stage1_data_council.py")
            self.assertNotIn(word, transforms_file, f"Found hardcoded domain string '{word}' in data_transforms.py")

    def test_agent_dynamic_sandbox_execution(self):
        """Verify Stage 1 sandbox dynamically executes agent-proposed Python snippets on non-sports data."""
        # Medical / Diabetes Dataset Example
        df_medical = pd.DataFrame({
            "Glucose": [148, 85, 183, 89, 137],
            "BMI": [33.6, 26.6, 23.3, 28.1, 43.1],
            "Age": [50, 31, 32, 21, 33],
            "Outcome": [1, 0, 1, 0, 1]
        })

        agent_web_suggestions = {
            "feature_code_snippets": [
                "df['Glucose_BMI_Ratio'] = df['Glucose'] / (df['BMI'] + 1e-5)",
                "df['Metabolic_Risk_Score'] = df['Glucose'] * df['Age'] / 100.0"
            ]
        }

        ledger = HypothesisLedger("/tmp/test_medical_ledger")
        council = Stage1DataCouncil(brain=MockBrain(), ledger=ledger, run_dir="/tmp/test_medical_run")
        
        df_enriched, gen_cols = council._extract_and_apply_web_formulas(df_medical, agent_web_suggestions, "Outcome")

        # Verify dynamic features were generated autonomously by agent code execution
        self.assertIn("Glucose_BMI_Ratio", df_enriched.columns)
        self.assertIn("Metabolic_Risk_Score", df_enriched.columns)
        self.assertIn("Glucose_BMI_Ratio", gen_cols)
        self.assertIn("Metabolic_Risk_Score", gen_cols)

    def test_data_transform_executor_sandbox(self):
        """Verify DataTransformExecutor executes agent-proposed code snippets on financial data."""
        # Financial / Housing Dataset Example
        df_housing = pd.DataFrame({
            "Square_Feet": [1500, 2200, 950, 3100],
            "Price": [350000, 520000, 210000, 890000],
            "Bedrooms": [3, 4, 2, 5],
            "Target_Class": [0, 1, 0, 1]
        })

        plan = {
            "agent_code_snippets": [
                "df['Price_per_SqFt'] = df['Price'] / df['Square_Feet']"
            ]
        }

        executor = DataTransformExecutor(df_housing, target_col="Target_Class", plan=plan)
        df_proc = executor.engineer_features_global()

        self.assertIn("Price_per_SqFt", df_proc.columns)


if __name__ == "__main__":
    unittest.main()
