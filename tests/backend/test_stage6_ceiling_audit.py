import pytest
from backend.brain.v5.stage6_ceiling_audit import CeilingAuditor


def test_ceiling_auditor_generates_report():
    data_summary = {
        "noise_ceiling": {
            "label_conflict_rate": 0.08,
            "noise_ceiling_estimate": 0.92,
            "noise_ceiling_type": "accuracy",
            "is_actionable_ceiling": True,
        },
        "label_conflict_rate": 0.08,
        "noise_ceiling_estimate": 0.92,
        "baseline_score_post": 0.91,
        "observed_gap_analysis": "Domain physics parameters needed to bridge remaining 8% gap.",
        "suggested_enrichment": [
            {
                "category": "Weather Data",
                "rationale": "Include ambient temperature and wind speed for athletic performance modeling.",
                "expected_impact": "high",
            }
        ],
    }

    auditor = CeilingAuditor()
    report = auditor.audit_ceiling(data_summary=data_summary, cv_score=0.915)

    assert report["status"] == "STOP_NEAR_CEILING"
    assert report["empirical_noise_ceiling"] == 0.92
    assert report["label_conflict_rate"] == 0.08
    assert len(report["suggested_enrichments"]) == 1
    assert report["suggested_enrichments"][0]["category"] == "Weather Data"
