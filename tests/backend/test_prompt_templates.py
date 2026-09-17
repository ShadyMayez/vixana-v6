"""Unit & Integration Verification Suite for Vixana Enhanced Agent Prompts.

Tests:
1. Availability and integrity of all system and role prompt files.
2. Verification of Dataset Personality and AMLB metric policy directives in prompts.
3. Verification of Chain-of-Thought (<thinking>) section stripping in SherlockAgent.
"""

from __future__ import annotations

from pathlib import Path
import unittest

from backend.agents.knowledge_registry import KnowledgeRegistry
from backend.agents.sherlock_agent import SherlockAgent


REPO_ROOT = Path(__file__).resolve().parents[2]
PROMPTS_DIR = REPO_ROOT / "backend" / "prompts"
ROLES_DIR = PROMPTS_DIR / "roles"


class TestPromptTemplates(unittest.TestCase):
    """Test suite ensuring all agent prompts are valid and contain enhanced directives."""

    def test_sherlock_system_prompt_integrity(self) -> None:
        """Verify sherlock_system_prompt.md contains Dataset Personality and AMLB metric rules."""
        path = PROMPTS_DIR / "sherlock_system_prompt.md"
        self.assertTrue(path.exists(), f"Missing {path}")
        text = path.read_text(encoding="utf-8")

        self.assertIn("Dataset Personality", text)
        self.assertIn("ROC-AUC", text)
        self.assertIn("Log-Loss", text)
        self.assertIn("RMSE", text)
        self.assertIn("<thinking>", text)
        self.assertIn("expected_gain", text)

    def test_plateau_escape_prompt_integrity(self) -> None:
        """Verify plateau_escape_prompt.md contains counterfactual diagnostic rules."""
        path = PROMPTS_DIR / "plateau_escape_prompt.md"
        self.assertTrue(path.exists(), f"Missing {path}")
        text = path.read_text(encoding="utf-8")

        self.assertIn("COUNTERFACTUAL DIAGNOSTIC PROTOCOL", text)
        self.assertIn("expected_gain", text)
        self.assertIn("counterfactual_diagnosis", text)

    def test_role_prompts_exist_and_non_empty(self) -> None:
        """Verify all role prompts exist and carry valid role instructions."""
        role_files = [
            "god_supervisor.txt",
            "data_reasoner.txt",
            "modeling_reasoner.txt",
            "advanced_lab_reasoner.txt",
            "critic_agent.txt",
            "recovery_agent.txt",
            "research_agent.txt",
        ]
        for name in role_files:
            path = ROLES_DIR / name
            self.assertTrue(path.exists(), f"Role prompt missing: {path}")
            text = path.read_text(encoding="utf-8")
            self.assertGreater(len(text), 100, f"Role prompt too short: {name}")

    def test_sherlock_thinking_block_extraction(self) -> None:
        """Verify SherlockAgent._extract_json_object strips <thinking> blocks cleanly."""
        sherlock = SherlockAgent(KnowledgeRegistry(PROMPTS_DIR))
        raw_llm_response = (
            "<thinking>\n"
            "Analyzing dataset: n=1000, p=20. Non-linearity gap is 0.045.\n"
            "Selecting GBDT model hypotheses.\n"
            "</thinking>\n"
            '{"data_nature": "standard_tabular", "task_type": "binary_classification"}'
        )

        extracted = sherlock._extract_json_object(raw_llm_response)
        self.assertIsNotNone(extracted)
        self.assertEqual(extracted.get("data_nature"), "standard_tabular")
        self.assertEqual(extracted.get("task_type"), "binary_classification")


if __name__ == "__main__":
    unittest.main()
