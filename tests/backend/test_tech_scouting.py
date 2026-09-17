"""Unit tests for Maintainer TechScoutingAgent report generation."""

import pytest
from pathlib import Path
from backend.brain.v5.tech_scouting_agent import TechScoutingAgent, ScoutingReport


def test_tech_scouting_report_generation(tmp_path):
    agent = TechScoutingAgent(output_dir=tmp_path)
    mock_briefs = [
        {
            "current_url": "https://arxiv.org/abs/2301.00000",
            "findings": [
                {"title": "LightGBM Tuning", "finding": "LightGBM with Optuna HPO achieved state of the art results."}
            ]
        }
    ]
    report = agent.run_scouting_pass(mock_briefs)
    
    assert isinstance(report, ScoutingReport)
    assert len(report.discovered_technologies) >= 1
    assert "Policy Notice" in report.to_markdown()

    # Check generated markdown artifact
    report_file = tmp_path / "scouting_report.md"
    assert report_file.is_file()
    content = report_file.read_text(encoding="utf-8")
    assert "Maintainer Action Items" in content
    assert "Policy Notice" in content
