"""
Tests for Skill-Match & Skill-Compiler System (Section 4).
"""

from unittest.mock import MagicMock
import pytest

try:
    import sentence_transformers
    HAS_SENTENCE_TRANSFORMERS = True
except ImportError:
    HAS_SENTENCE_TRANSFORMERS = False

from backend.hypothesis.hypothesis_ledger import HypothesisLedger
from backend.skills.skill_compiler_agent import SkillCompilerAgent, sanitize_skill_object
from backend.skills.skill_match_agent import SkillMatchAgent, compute_dataset_fingerprint, cosine_similarity


def test_dataset_fingerprint_and_similarity():
    """Verify 5D vector fingerprint computation and cosine similarity."""
    if not HAS_SENTENCE_TRANSFORMERS:
        pytest.skip("sentence_transformers not installed in locked environment")
    summary1 = {"n_rows": 1000, "n_cols": 20, "imbalance_ratio": 1.5, "missing_pct": 0.05, "task_type": "classification"}
    summary2 = {"n_rows": 1200, "n_cols": 22, "imbalance_ratio": 1.4, "missing_pct": 0.04, "task_type": "classification"}

    fp1 = compute_dataset_fingerprint(summary1)
    fp2 = compute_dataset_fingerprint(summary2)

    sim = cosine_similarity(fp1, fp2)
    assert sim > 0.95


def test_schema_version_filtering():
    """Verify SkillMatchAgent strictly rejects skills with mismatched schema_version."""
    if not HAS_SENTENCE_TRANSFORMERS:
        pytest.skip("sentence_transformers not installed in locked environment")
    old_skill = {
        "schema_version": "1.0",
        "fingerprint_criteria": {"n_rows": 1000, "n_cols": 20, "task_type": "classification"},
        "recommended_starting_plan": {"balancing": "smote"},
    }

    new_skill = {
        "schema_version": "2.0",
        "fingerprint_criteria": {"n_rows": 1000, "n_cols": 20, "task_type": "classification"},
        "recommended_starting_plan": {"balancing": "none"},
    }

    matcher = SkillMatchAgent(skill_store=[old_skill, new_skill], schema_version="2.0")

    summary = {"n_rows": 1000, "n_cols": 20, "task_type": "classification"}
    matched = matcher.find_best_matching_skill(summary, min_similarity=0.8)

    assert matched is not None
    assert matched["schema_version"] == "2.0"
    assert matched["recommended_starting_plan"]["balancing"] == "none"


def test_skill_compiler_sanitization():
    """Verify sanitization pass redacts column names, emails, paths, and literal values."""
    raw_skill = {
        "fingerprint_criteria": {"n_rows": 500},
        "recommended_starting_plan": {
            "drop_features": ["ssn", "user_email"],
            "numeric_cols": ["age", "salary"],
            "physics_signature": {"bmi": "weight / height"},
        },
        "named_pitfalls": ["Failed at user@example.com on /var/data/users.csv"],
        "schema_version": "2.0",
    }

    clean = sanitize_skill_object(raw_skill)

    # Check redacted pitfalls
    pitfall_text = clean["named_pitfalls"][0]
    assert "[REDACTED_EMAIL]" in pitfall_text
    assert "[REDACTED_PATH]" in pitfall_text

    # Check anonymized column lists
    plan = clean["recommended_starting_plan"]
    assert plan["drop_features"] == ["feature_1", "feature_2"]
    assert plan["numeric_cols"] == ["feature_1", "feature_2"]
    assert plan["physics_signature"] == {}


def test_weighted_run_count_merging():
    """Verify merging skills weights on run count (20-run skill dominates 1-run skill)."""
    compiler = SkillCompilerAgent(schema_version="2.0")

    skill_20_runs = {
        "schema_version": "2.0",
        "run_count": 20,
        "realistic_ceiling_observed": 0.90,
        "named_pitfalls": ["Pitfall A"],
        "recommended_starting_plan": {"scaling": "quantile_normal"},
    }

    skill_1_run = {
        "schema_version": "2.0",
        "run_count": 1,
        "realistic_ceiling_observed": 0.70,
        "named_pitfalls": ["Pitfall B"],
        "recommended_starting_plan": {"scaling": "none"},
    }

    merged = compiler.merge_skills(skill_20_runs, skill_1_run)

    assert merged["run_count"] == 21
    # Weighted average: (0.90*20 + 0.70*1) / 21 = 18.7 / 21 = 0.8905
    assert abs(merged["realistic_ceiling_observed"] - 0.8905) < 0.01
    # Dominant plan comes from 20-run skill
    assert merged["recommended_starting_plan"]["scaling"] == "quantile_normal"
    assert "Pitfall A" in merged["named_pitfalls"]
    assert "Pitfall B" in merged["named_pitfalls"]
