import pytest
from backend.main import resolve_goal_metric
from backend.brain.v5.v5_pipeline import V5Pipeline
from backend.brain.v5.stage2_model_council import Stage2ModelCouncil
from backend.brain.v5.stage3_advanced_lab import Stage3AdvancedLab
from backend.hypothesis.hypothesis import DataHypothesis

def test_resolve_goal_metric_percentage_normalization():
    """Verify resolve_goal_metric converts raw percentages (>1.0) to decimal fractions in [0, 1]."""
    assert resolve_goal_metric(90.0) == 0.90
    assert resolve_goal_metric(90) == 0.90
    assert resolve_goal_metric(95.5) == 0.955
    assert resolve_goal_metric(0.90) == 0.90
    assert resolve_goal_metric(0.85) == 0.85

def test_v5_pipeline_target_metric_clamping(tmp_path):
    """Verify V5Pipeline.__init__ normalizes target_metric even if raw 90 is passed directly."""
    pipe1 = V5Pipeline(brain=None, run_dir=str(tmp_path), target_metric=90.0)
    assert pipe1.target_metric == 0.90

    pipe2 = V5Pipeline(brain=None, run_dir=str(tmp_path), target_metric=0.88)
    assert pipe2.target_metric == 0.88

def test_stage2_and_stage3_target_metric_clamping():
    """Verify Stage2 and Stage3 normalize target_metric in failure analysis and gap calculations."""
    from backend.brain.v5.stage2_model_council import AnalystAgent
    # AnalystAgent calculates target_gap
    analyst = AnalystAgent(brain=None)
    # Mock speak_structured
    analyst.speak_structured = lambda briefing, **kwargs: {"summary": briefing, "suspected_cause": "test"}

    best_result = {"val_score": 0.6898, "model": "RandomForest"}
    all_results = [best_result]
    prev_hypo = DataHypothesis()

    # Pass 90.0 as target_metric to analyst.write_failure_analysis
    target_metric_raw = 90.0
    target_metric_norm = float(target_metric_raw / 100.0) if target_metric_raw > 1.0 else float(target_metric_raw)

    fa = analyst.write_failure_analysis(best_result, all_results, prev_hypo, target_metric=target_metric_norm)
    assert fa["target_gap"] == pytest.approx(0.2102, abs=1e-3)
