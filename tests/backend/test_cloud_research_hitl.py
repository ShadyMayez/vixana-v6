"""
Tests for Opt-In Cloud Research (Section 3) & Allowlisted HITL Package Flow (Section 6).
"""

from unittest.mock import MagicMock
import pytest

from backend.brain.v5.cloud_research_agent import CloudResearchAgent
from backend.hitl.hitl_package_installer import (
    PRE_VETTED_ALLOWLIST,
    execute_approved_package_install,
    propose_package_install,
)


def test_cloud_research_opt_in_toggle():
    """Verify CloudResearchAgent obeys cloud_enabled toggle."""
    mock_brain = MagicMock()
    mock_brain.reason.return_value = {
        "domain_insights": "Sports combine metrics require game production context.",
        "grounded_sources": ["https://arxiv.org/abs/example"],
        "suggested_features": ["college_stat_ratio"],
    }

    # Disabled case
    agent_disabled = CloudResearchAgent(mock_brain, cloud_enabled=False)
    res_disabled = agent_disabled.perform_cloud_research("sports", {}, {})
    assert res_disabled["cloud_enabled"] is False

    # Enabled case
    agent_enabled = CloudResearchAgent(mock_brain, cloud_enabled=True)
    res_enabled = agent_enabled.perform_cloud_research(
        domain_name="sports",
        target_facts={"n_rows": 500},
        column_facts={"height": {"dtype": "float64", "missing_pct": 0.0}},
    )
    assert res_enabled["cloud_enabled"] is True
    assert "Sports combine" in res_enabled["domain_insights"]


def test_hitl_installer_unknown_package_is_research_only():
    """An empty registry keeps every web-discovered package non-executable."""
    proposal = propose_package_install("unvetted_random_pkg")
    assert proposal["registry_status"] == "unknown"
    assert proposal["installable"] is False
    assert proposal["static_command"] is None


def test_hitl_installer_human_approval_gate():
    """Verify installer requires human approval before executing."""
    # Approval rejected by user
    res_rejected = execute_approved_package_install("optuna", human_approved=False)
    assert res_rejected["installed"] is False
    assert "rejected" in res_rejected["reason"]

    with pytest.raises(ValueError, match="No exact vetted registry entry"):
        execute_approved_package_install("optuna", human_approved=True)
