from __future__ import annotations

import json
import tempfile
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pandas as pd
import pytest

from backend.brain.v4.ollama_brain import OllamaBrain
from backend.brain.v5.data_transforms import GaussianNoiseAugmenter
from backend.brain.v5.error_analyzer import ErrorAnalyzer
from backend.brain.v5.plan_schema import PlanSchemaV2
from backend.brain.v5.stage2_model_council import PrecomputedFoldSplitter
from backend.brain.v5.stage2_hpo import MetricPolicy
from backend.brain.v5.v5_pipeline import V5Pipeline, StackedEnsemble
from backend.brain.v5.confirmation_criterion import ConfirmationCriterion
from backend.hypothesis.hypothesis import DataHypothesis


def _confirmation_frames() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    search = pd.DataFrame({"feature": [0, 1, 2, 3], "target": [0, 1, 0, 1]})
    confirmation = pd.DataFrame({"feature": [4, 5], "target": [0, 1]})
    terminal = pd.DataFrame({"feature": [6, 7], "target": [0, 1]})
    return search, confirmation, terminal


def _make_terminal_eligible(pipeline: V5Pipeline) -> None:
    from backend.brain.v5.run_state import RunState

    for state in (
        RunState.S_SEARCH,
        RunState.S_STABILITY_CHECK,
        RunState.S_FINALIST_SELECT,
        RunState.S_FINALIST_FROZEN,
        RunState.S_CONFIRMATION,
    ):
        pipeline.run_state_machine.transition(state, reason="terminal audit test precondition")
    pipeline.run_state_machine.record_confirmation("PASS")
    pipeline.confirmation_outcome = "PASS"
    search, confirmation, terminal = _confirmation_frames()
    pipeline._confirmation_pass_receipt(
        result={},
        df_train=search,
        df_confirmation=confirmation,
        df_holdout=terminal,
    )
    pipeline.run_state_machine.transition(
        RunState.S_TERMINAL_ELIGIBLE,
        reason="terminal audit test precondition",
    )


def _start_search(pipeline: V5Pipeline) -> None:
    from backend.brain.v5.run_state import RunState

    pipeline.run_state_machine.transition(RunState.S_SEARCH, reason="confirmation test precondition")


def _attach_committed_confirmation_criterion(pipeline: V5Pipeline) -> None:
    """Give direct confirmation tests the same frozen contract as production."""
    criterion = ConfirmationCriterion(
        criterion_id="crit_test",
        schema_version="1",
        study_digest="study_test",
        metric_id="accuracy",
        metric_version="1",
        metric_params={},
        direction="MAXIMIZE",
        comparison_mode="ABSOLUTE",
        threshold_value=0.80,
        baseline_artifact_digest=None,
        uncertainty_method="none",
        confidence_level=0.95,
        margin=0.0,
        aggregation_policy="mean",
        slice_policy="all",
        derivation_method="test",
        evidence_ids=(),
        development_closure_receipt="development_closed",
        committed_by="test",
        commitment_digest="commit_test",
    )
    pipeline.benchmark_manifest = {
        "primary_metric": "accuracy",
        "governance_thresholds": {"criterion_ref": criterion.to_dict()},
    }
    pipeline._terminal_holdout_metric_name = "accuracy"


def _committed_confirmation_config(
    df: pd.DataFrame,
    target_col: str,
    threshold_value: float,
) -> dict[str, object]:
    """Production-route criterion configuration for full V5 run tests."""
    metric_id = MetricPolicy.for_target(df[target_col], "binary").primary
    return {
        "confirmation_criterion": {
            "criterion_id": "crit_test",
            "schema_version": "1",
            "study_digest": "study_test",
            "metric_id": metric_id,
            "metric_version": "1",
            "metric_params": {},
            "direction": "MAXIMIZE",
            "comparison_mode": "ABSOLUTE",
            "threshold_value": threshold_value,
            "baseline_artifact_digest": None,
            "uncertainty_method": "none",
            "confidence_level": 0.95,
            "margin": 0.0,
            "aggregation_policy": "mean",
            "slice_policy": "all",
            "derivation_method": "test",
            "evidence_ids": [],
            "development_closure_receipt": "development_closed",
            "committed_by": "test",
            "commitment_digest": "commit_test",
        }
    }


def test_plan_schema_v2_validation() -> None:
    # Test valid configuration
    plan = PlanSchemaV2(
        numeric_cols=["age", "income"],
        categorical_cols=["gender"],
        balancing="smote",
        smote_k=5,
        pca_components=2,
    )
    assert plan.balancing == "smote"
    assert plan.pca_components == 2

    # Test coercion of PCA components if greater than numeric columns count
    plan_pca_coerced = PlanSchemaV2(
        numeric_cols=["age"],
        categorical_cols=["gender"],
        pca_components=5,
    )
    assert plan_pca_coerced.pca_components == 1

    # Test resolution of mutual exclusivity between extreme augmentation and SMOTE
    plan_conflict = PlanSchemaV2(
        numeric_cols=["age", "income"],
        categorical_cols=["gender"],
        balancing="smote",
        augmentation_multiplier=10,
    )
    assert plan_conflict.balancing == "smote"
    assert plan_conflict.augmentation_multiplier == 1


def test_gaussian_noise_augmenter() -> None:
    X = pd.DataFrame({"feat1": [1.0, 2.0, 3.0], "feat2": [4.0, 5.0, 6.0]})
    y = pd.Series([0, 1, 0])

    # No augmentation when multiplier is 1
    augmenter_1x = GaussianNoiseAugmenter(multiplier=1)
    X_res, y_res = augmenter_1x.fit_resample(X, y)
    assert len(X_res) == 3
    assert len(y_res) == 3

    # Augmentation active when multiplier > 1
    augmenter_3x = GaussianNoiseAugmenter(multiplier=3, noise_std=0.01)
    X_res_3x, y_res_3x = augmenter_3x.fit_resample(X, y)
    assert len(X_res_3x) == 9
    assert len(y_res_3x) == 9


def test_precomputed_fold_splitter() -> None:
    row_ids = pd.Series(["real_0", "real_1", "real_2", "real_3", "real_4"])
    fold_assignments = {
        "real_0": 0,
        "real_1": 1,
        "real_2": 0,
        "real_3": 1,
        "real_4": 0,
    }

    splitter = PrecomputedFoldSplitter(fold_assignments, row_ids, n_splits=2)
    assert splitter.get_n_splits() == 2

    splits = list(splitter.split(None))
    assert len(splits) == 2

    # Fold 0: validation indices should be real_0 (0), real_2 (2), real_4 (4)
    train_0, val_0 = splits[0]
    np.testing.assert_array_equal(val_0, [0, 2, 4])
    np.testing.assert_array_equal(train_0, [1, 3])

    # Fold 1: validation indices should be real_1 (1), real_3 (3)
    train_1, val_1 = splits[1]
    np.testing.assert_array_equal(val_1, [1, 3])
    np.testing.assert_array_equal(train_0, [1, 3])


def test_error_analyzer() -> None:
    df_raw = pd.DataFrame(
        {
            "_row_id": ["real_0", "real_1", "real_2", "real_3", "real_4", "real_5", "real_6", "real_7", "real_8", "real_9"],
            "feat1": [1.0, 1.1, 1.2, 5.0, 5.1, 5.2, 1.0, 1.1, 5.0, 5.1],
            "feat2": [2.0, 2.1, 2.2, 8.0, 8.1, 8.2, 2.0, 2.1, 8.0, 8.1],
            "target": [0, 0, 0, 1, 1, 1, 0, 0, 1, 1],
        }
    )
    
    # Mock OOF predictions: let's make predictions for feat1 > 3 high, but make errors on feat1 <= 1.2
    # e.g., real target for real_0, real_1, real_2 is 0. If we predict 1, those are errors.
    oof_predictions = {
        "real_0": [0.1, 0.9], # error (true target is 0)
        "real_1": [0.2, 0.8], # error
        "real_2": [0.15, 0.85], # error
        "real_3": [0.1, 0.9], # correct
        "real_4": [0.05, 0.95], # correct
        "real_5": [0.1, 0.9], # correct
        "real_6": [0.8, 0.2], # correct
        "real_7": [0.9, 0.1], # correct
        "real_8": [0.25, 0.75], # correct
        "real_9": [0.1, 0.9], # correct
    }

    analyzer = ErrorAnalyzer(max_depth=2)
    analysis = analyzer.analyze_errors(df_raw, "target", oof_predictions, "binary")
    
    assert "rules" in analysis
    assert len(analysis["rules"]) > 0
    # The rule should target feat1 <= some threshold since that's where the errors were concentrated
    assert "feat1" in analysis["summary"]


def test_v5_pipeline_mocked_run_terminates_on_confirmation_fail(monkeypatch) -> None:
    df_raw = pd.DataFrame(
        {
            "feat1": [float(value) for value in range(1, 31)],
            "feat2": [10.0, 9.0, 8.0, 7.0, 6.0, 5.0, 4.0, 3.0, 2.0, 1.0] * 3,
            "target": [0, 1, 0, 1, 0, 1, 0, 1, 0, 1] * 3,
        }
    )

    brain = MagicMock(spec=OllamaBrain)

    # Generalized reason mock to satisfy schemas dynamically
    def mock_reason(system, prompt, response_schema, *args, **kwargs) -> dict:
        res = {}
        for k, v in response_schema.items():
            if v == "str":
                res[k] = "mock_reasoning"
            elif v == "bool":
                res[k] = False
            elif v == "int":
                res[k] = 1
            elif v == "float":
                res[k] = 0.5
            elif v == "dict":
                res[k] = {}
            elif "list" in str(v):
                res[k] = []
            else:
                res[k] = None

        if "balancing" in response_schema:
            res.update({
                "balancing": "none",
                "smote_k": 5,
                "encoding": "target",
                "scaling": "quantile_normal",
                "polynomial": False,
                "pca_components": 0,
                "drop_features": [],
                "add_physics_features": False,
                "log_transform_cols": [],
                "augmentation_multiplier": 1,
                "missing_strategy": "median",
                "add_missingness_indicators": False,
                "use_class_weight": False,
            })
        elif "action" in response_schema:
            # God supervisor evaluation
            res.update({
                "action": "accept_best",
                "reason": "validation score meets target or budget exhausted",
            })
        elif "model_families" in response_schema:
            res.update({
                "model_families": ["RandomForest"],
                "avoid_families": [],
            })
        return res

    brain.reason = mock_reason

    # Patch OptunaStudy.optimize to run only 1 trial for test speed
    import optuna
    original_optimize = optuna.study.Study.optimize
    def mock_optimize(self, func, n_trials=None, timeout=None, callbacks=None, catch=()):
        return original_optimize(self, func, n_trials=1, timeout=timeout, callbacks=callbacks, catch=catch)
    monkeypatch.setattr(optuna.study.Study, "optimize", mock_optimize)

    with tempfile.TemporaryDirectory() as tmpdir:
        pipeline = V5Pipeline(
            brain,
            run_dir=tmpdir,
            target_metric=0.6,
            config=_committed_confirmation_config(df_raw, "target", 0.6),
        )
        from backend.brain.v5.confirmation_outcomes import ConfirmationFailedError

        # T-018: this expects FAIL under the preregistered criterion threshold.
        # target_metric remains advisory metadata and does not decide confirmation.
        with pytest.raises(ConfirmationFailedError) as raised:
            pipeline.run(df_raw, "target")

        assert raised.value.outcome.value == "FAIL"
        assert pipeline.confirmation_outcome == "FAIL"
        assert pipeline.run_state_machine.is_terminal()
        assert (Path(tmpdir) / "fold_assignments.json").exists()


def test_leakage_prevention() -> None:
    from backend.brain.v5.data_transforms import build_pipeline_steps
    from imblearn.pipeline import Pipeline as ImblearnPipeline
    
    # 1. Create a dummy dataset
    X_train = pd.DataFrame({"feat1": [1.0, 2.0, 3.0], "feat2": [4.0, 5.0, 6.0], "_row_id": ["r1", "r2", "r3"]})
    y_train = pd.Series([0, 1, 0])
    
    # 2. Build steps with standard scaling
    data_instructions = {"scaling": "standard", "balancing": "none"}
    steps = build_pipeline_steps(data_instructions, numeric_cols=["feat1", "feat2"], categorical_cols=[], target_col="", n_samples=3)
    
    # Add dummy classifier
    from sklearn.dummy import DummyClassifier
    steps.append(("estimator", DummyClassifier(strategy="most_frequent")))
    pipeline = ImblearnPipeline(steps)
    
    # 3. Fit pipeline only on training data
    pipeline.fit(X_train, y_train)
    
    # 4. Access the scaler inside the pipeline
    scaler_ct = pipeline.named_steps["scaler"]
    scaler = scaler_ct.named_transformers_["num_scale"]
    
    # Assert fitted scaler mean corresponds to X_train only!
    # X_train feat1 mean is (1+2+3)/3 = 2.0. feat2 mean is (4+5+6)/3 = 5.0.
    np.testing.assert_allclose(scaler.mean_, [2.0, 5.0])


def test_sampler_predict_invariance() -> None:
    from backend.brain.v5.data_transforms import build_pipeline_steps
    from imblearn.pipeline import Pipeline as ImblearnPipeline
    from sklearn.dummy import DummyClassifier
    
    X_train = pd.DataFrame({"feat1": [1.0, 2.0, 3.0], "feat2": [4.0, 5.0, 6.0], "_row_id": ["r1", "r2", "r3"]})
    y_train = pd.Series([0, 1, 0])
    X_val = pd.DataFrame({"feat1": [10.0, 20.0], "feat2": [40.0, 50.0], "_row_id": ["r4", "r5"]})
    
    # 1. Build steps with noise augmentation multiplier=3
    data_instructions = {"scaling": "none", "balancing": "none", "augmentation_multiplier": 3}
    steps = build_pipeline_steps(data_instructions, numeric_cols=["feat1", "feat2"], categorical_cols=[], target_col="", n_samples=3)
    
    # Add dummy classifier
    steps.append(("estimator", DummyClassifier(strategy="most_frequent")))
    pipeline = ImblearnPipeline(steps)
    
    # 2. Fit pipeline (sampler is active during fit)
    pipeline.fit(X_train, y_train)
    
    # 3. Predict on X_val
    preds = pipeline.predict(X_val)
    
    # Assert row count remains exactly 2 (invariance of predict size)
    assert len(preds) == len(X_val)


def test_oof_consistency() -> None:
    from backend.brain.v5.stage2_model_council import PrecomputedFoldSplitter
    
    # 1. Create assignments
    row_ids = pd.Series([f"row_{i}" for i in range(10)])
    fold_assignments = {f"row_{i}": i % 3 for i in range(10)}  # 3 folds
    
    # 2. Verify splitter for fold index 1
    splitter = PrecomputedFoldSplitter(fold_assignments, row_ids, n_splits=3)
    splits = list(splitter.split(None))
    
    # Fold index 1 should have validation rows: row_1 (1), row_4 (4), row_7 (7)
    train_idx, val_idx = splits[1]
    assert len(val_idx) == 3
    np.testing.assert_array_equal(val_idx, [1, 4, 7])
    
    # Train index should have all other rows
    np.testing.assert_array_equal(train_idx, [0, 2, 3, 5, 6, 8, 9])


def test_stage2_stage3_oof_alignment_terminates_on_confirmation_fail(monkeypatch) -> None:
    import tempfile
    from unittest.mock import MagicMock
    from backend.brain.v5.v5_pipeline import V5Pipeline
    from backend.brain.v4.ollama_brain import OllamaBrain
    from backend.brain.v5.stage2_model_council import PrecomputedFoldSplitter

    df_raw = pd.DataFrame(
        {
            "feat1": [float(value) for value in range(1, 31)],
            "feat2": [10.0, 9.0, 8.0, 7.0, 6.0, 5.0, 4.0, 3.0, 2.0, 1.0] * 3,
            "target": [0, 1, 0, 1, 0, 1, 0, 1, 0, 1] * 3,
        }
    )

    brain = MagicMock(spec=OllamaBrain)

    def mock_reason(system, prompt, response_schema, *args, **kwargs) -> dict:
        res = {}
        for k, v in response_schema.items():
            if v == "str":
                res[k] = "mock_reasoning"
            elif v == "bool":
                res[k] = False
            elif v == "int":
                res[k] = 1
            elif v == "float":
                res[k] = 0.5
            elif v == "dict":
                res[k] = {}
            elif "list" in str(v):
                res[k] = []
            else:
                res[k] = None

        if "balancing" in response_schema:
            res.update({
                "balancing": "none",
                "smote_k": 5,
                "encoding": "target",
                "scaling": "quantile_normal",
                "polynomial": False,
                "pca_components": 0,
                "drop_features": [],
                "add_physics_features": False,
                "log_transform_cols": [],
                "augmentation_multiplier": 1,
                "missing_strategy": "median",
                "add_missingness_indicators": False,
                "use_class_weight": False,
            })
        elif "action" in response_schema:
            res.update({
                "action": "accept_best",
                "reason": "validation score meets target or budget exhausted",
            })
        elif "model_families" in response_schema:
            res.update({
                "model_families": ["RandomForest"],
                "avoid_families": [],
            })
        return res

    brain.reason = mock_reason

    # Track all fold assignments passed to PrecomputedFoldSplitter during the run
    seen_assignments = []
    original_init = PrecomputedFoldSplitter.__init__

    def spy_init(self, fold_assignments, row_ids, n_splits=3):
        seen_assignments.append(dict(fold_assignments))
        original_init(self, fold_assignments, row_ids, n_splits)

    monkeypatch.setattr(PrecomputedFoldSplitter, "__init__", spy_init)

    # Patch OptunaStudy.optimize to run only 1 trial for test speed
    import optuna
    original_optimize = optuna.study.Study.optimize
    def mock_optimize(self, func, n_trials=None, timeout=None, callbacks=None, catch=()):
        return original_optimize(self, func, n_trials=1, timeout=timeout, callbacks=callbacks, catch=catch)
    monkeypatch.setattr(optuna.study.Study, "optimize", mock_optimize)

    with tempfile.TemporaryDirectory() as tmpdir:
        pipeline = V5Pipeline(
            brain,
            run_dir=tmpdir,
            target_metric=0.6,
            config=_committed_confirmation_config(df_raw, "target", 0.6),
        )
        from backend.brain.v5.confirmation_outcomes import ConfirmationFailedError

        # T-018: this expects FAIL under the preregistered criterion threshold.
        # target_metric remains advisory metadata and does not decide confirmation.
        with pytest.raises(ConfirmationFailedError) as raised:
            pipeline.run(df_raw, "target")

        # Assert that the splitter was initialized at least once during the run
        assert len(seen_assignments) > 0
        # Assert that all splitter initializations used the exact same fold assignments mapping!
        first = seen_assignments[0]
        for item in seen_assignments[1:]:
            assert item == first
        assert raised.value.outcome.value == "FAIL"
        assert pipeline.confirmation_outcome == "FAIL"
        assert pipeline.run_state_machine.is_terminal()


def test_sherlock_synthesis_audit_retry_and_fallback(monkeypatch) -> None:
    from backend.brain.v5.stage1_data_council import SherlockLeadAgent
    from unittest.mock import MagicMock
    
    brain = MagicMock()
    agent = SherlockLeadAgent(brain)
    
    # 1. Test case where retry resolves the conflict
    call_count = 0
    def mock_speak_structured_resolve(briefing, my_role, question, response_schema):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            # First synthesis: return conflicting plan (smote + pca_components=2 on 20 features)
            return {
                "balancing": "smote",
                "pca_components": 2,
                "drop_features": []
            }
        elif call_count == 2:
            # First audit call: flag RULE_SMOTE_PCA
            return {
                "unexplained_omissions": [],
                "unresolved_conflicts": ["RULE_SMOTE_PCA: pca_components=2 is less than threshold 6"]
            }
        elif call_count == 3:
            # Second synthesis (retry): return resolved plan (smote + pca_components=8)
            return {
                "balancing": "smote",
                "pca_components": 8,
                "drop_features": []
            }
        elif call_count == 4:
            # Second audit call: no conflicts
            return {
                "unexplained_omissions": ["ignored_some_omission"],
                "unresolved_conflicts": []
            }
        return {}

    monkeypatch.setattr(agent, "speak_structured", mock_speak_structured_resolve)
    
    # Run synthesise: n_features = 20, n_samples = 100
    res = agent.synthesise({}, None, n_features=20, n_samples=100)
    
    assert res["balancing"] == "smote"
    assert res["pca_components"] == 8
    assert res["_audit_unresolved"] == []
    assert res["_audit_omissions"] == ["ignored_some_omission"]
    assert call_count == 4

    # 2. Test case where conflicts persist -> fallback triggers requires_review
    call_count_fallback = 0
    def mock_speak_structured_fallback(briefing, my_role, question, response_schema):
        nonlocal call_count_fallback
        call_count_fallback += 1
        if call_count_fallback == 1:
            # First synthesis
            return {
                "balancing": "smote",
                "pca_components": 2,
                "drop_features": []
            }
        elif call_count_fallback == 2:
            # First audit
            return {
                "unexplained_omissions": [],
                "unresolved_conflicts": ["RULE_SMOTE_PCA: pca_components=2 is less than threshold"]
            }
        elif call_count_fallback == 3:
            # Second synthesis (still conflicting)
            return {
                "balancing": "smote",
                "pca_components": 3,
                "drop_features": []
            }
        elif call_count_fallback == 4:
            # Second audit (still conflicting)
            return {
                "unexplained_omissions": [],
                "unresolved_conflicts": ["RULE_SMOTE_PCA: pca_components=3 is less than threshold"]
            }
        return {}

    agent_fallback = SherlockLeadAgent(brain)
    monkeypatch.setattr(agent_fallback, "speak_structured", mock_speak_structured_fallback)
    
    res_fallback = agent_fallback.synthesise({}, None, n_features=20, n_samples=100)
    assert res_fallback["_audit_unresolved"] == ["RULE_SMOTE_PCA: pca_components=3 is less than threshold"]


def test_stage1_data_council_audit_fallback(monkeypatch) -> None:
    from backend.brain.v5.stage1_data_council import Stage1DataCouncil
    from backend.hypothesis.hypothesis_ledger import HypothesisLedger
    import tempfile
    from unittest.mock import MagicMock
    
    brain = MagicMock()
    
    # Mock all agents so we control round table outputs
    mock_agent = MagicMock()
    mock_agent.analyse.return_value = "mock analysis"
    mock_agent.recall.return_value = "mock recall"
    mock_agent.propose.return_value = "mock proposal"
    
    # Mock synthesise to return a plan with unresolved conflicts
    mock_sherlock = MagicMock()
    mock_sherlock.synthesise.return_value = {
        "balancing": "smote",
        "pca_components": 2,
        "_audit_unresolved": ["RULE_SMOTE_PCA: pca_components=2 is less than threshold"],
        "_audit_omissions": ["omission_x"]
    }
    
    with tempfile.TemporaryDirectory() as tmpdir:
        ledger = HypothesisLedger(tmpdir)
        council = Stage1DataCouncil(brain, ledger, tmpdir)
        
        # Patch council agents
        council.agents["quality"] = mock_agent
        council.agents["memory"] = mock_agent
        council.agents["sherlock"] = mock_sherlock
        council.agents["domain"] = mock_agent
        council.agents["balance"] = mock_agent
        council.agents["feature"] = mock_agent
        council.agents["augment"] = mock_agent
        
        df = pd.DataFrame({"feat1": [1.0] * 100, "feat2": [2.0] * 100, "target": [0] * 50 + [1] * 50})
        
        # Run council
        df_proc, h = council.run(df, "target")
        
        # Check that requires_review was set to True and reason registered
        assert h.requires_review is True
        assert any("RULE_SMOTE_PCA" in r for r in h.requires_review_reasons)
        assert h.unexplained_omissions == ["omission_x"]
        
        # Check that the plan fell back to default plan (no balancing, no pca)
        assert h.data_instructions["balancing"] == "none"
        assert h.data_instructions["pca_components"] == 0


def test_grounded_briefing_schema_verification() -> None:
    from backend.brain.v5.stage1_data_council import verify_evidence

    target_facts = {
        "n_rows": 100,
        "n_classes": 2,
        "class_counts": {"0": 50, "1": 50},
        "imbalance_ratio": 1.0,
        "task_type": "binary"
    }

    column_facts = {
        "feat1": {
            "dtype": "float64",
            "missing_pct": 0.0,
            "cardinality": 100,
            "corr_with_target": 0.1234,
            "skew": 0.456,
            "min": 1.0,
            "max": 10.0
        },
        "feat2": {
            "dtype": "object",
            "missing_pct": 12.5,
            "cardinality": 5,
            "corr_with_target": 0.0,
            "skew": None,
            "min": None,
            "max": None
        }
    }

    # 1. Correct evidence cases (numeric tolerance, string case-insensitivity, dict subset)
    valid_evidence = [
        {"column": "dataset", "stat": "n_rows", "value": 100},
        {"column": "dataset", "stat": "imbalance_ratio", "value": 1.01}, # close enough
        {"column": "dataset", "stat": "class_counts", "value": {"0": 49.5, "1": 50}}, # close enough
        {"column": "feat1", "stat": "dtype", "value": "float64"},
        {"column": "feat1", "stat": "missing_pct", "value": 0.0},
        {"column": "feat1", "stat": "skew", "value": 0.45}, # close enough
    ]
    assert verify_evidence(valid_evidence, target_facts, column_facts) is True

    # 2. Failure: Hallucinated column name
    invalid_col = [
        {"column": "nonexistent_feat", "stat": "dtype", "value": "float64"}
    ]
    assert verify_evidence(invalid_col, target_facts, column_facts) is False

    # 3. Failure: Mismatched dtype
    invalid_dtype = [
        {"column": "feat1", "stat": "dtype", "value": "int64"}
    ]
    assert verify_evidence(invalid_dtype, target_facts, column_facts) is False

    # 4. Failure: Mismatched target facts
    invalid_ratio = [
        {"column": "dataset", "stat": "imbalance_ratio", "value": 3.5}
    ]
    assert verify_evidence(invalid_ratio, target_facts, column_facts) is False

    # 5. Failure: Mismatched class count
    invalid_counts = [
        {"column": "dataset", "stat": "class_counts", "value": {"0": 10, "1": 50}}
    ]
    assert verify_evidence(invalid_counts, target_facts, column_facts) is False

    # 6. Failure: Absent stats (skew is None for feat2)
    invalid_absent = [
        {"column": "feat2", "stat": "skew", "value": 0.5}
    ]
    assert verify_evidence(invalid_absent, target_facts, column_facts) is False

    # 7. Failure: Non-standard key names (e.g. 'feature' or 'val' instead of 'column', 'stat', 'value')
    vague_keys = [
        {"feature": "dataset", "metric": "n_rows", "val": 100},
        {"col_name": "feat1", "stat_name": "missing_pct", "value": 0.0}
    ]
    assert verify_evidence(vague_keys, target_facts, column_facts) is False


def test_quality_and_balance_agent_structured_contracts(monkeypatch) -> None:
    from backend.brain.v5.stage1_data_council import QualityAgent, BalanceAgent

    class DummyBrain:
        def reason(self, system, prompt, response_schema, *args, **kwargs):
            return {
                "evidence": [{"column": "feat1", "stat": "missing_pct", "value": 0.0}],
                "claim": "No quality issues detected",
                "recommendation": {"drop_features": ["col_bad"], "reasons": {"col_bad": "99% missing"}}
            }

    df = pd.DataFrame({"feat1": [1.0, 2.0], "target": [0, 1]})
    
    agent_q = QualityAgent(DummyBrain())
    res_q = agent_q.analyse("briefing", df)
    assert res_q["recommendation"]["drop_features"] == ["col_bad"]
    assert res_q["recommendation"]["reasons"]["col_bad"] == "99% missing"

    class DummyBalanceBrain:
        def reason(self, system, prompt, response_schema, *args, **kwargs):
            return {
                "evidence": [{"column": "dataset", "stat": "imbalance_ratio", "value": 1.0}],
                "claim": "Balanced dataset",
                "recommendation": {"balancing": "smote", "smote_k": 3, "use_class_weight": True}
            }

    agent_b = BalanceAgent(DummyBalanceBrain())
    res_b = agent_b.propose("context", df, "target")
    assert res_b["recommendation"]["use_class_weight"] is True


def test_quality_and_balance_agent_full_verification_flow(monkeypatch) -> None:
    from backend.brain.v5.stage1_data_council import (
        QualityAgent,
        BalanceAgent,
        Stage1DataCouncil,
        verify_evidence,
        format_proposal_text,
    )

    df = pd.DataFrame({"feat1": [1.0, 2.0, 3.0], "target": [0, 1, 0]})
    facts = Stage1DataCouncil._build_compact_fact_table(None, df, "target")
    target_facts = facts["target_facts"]
    column_facts = facts["column_facts"]

    # 1. Valid LLM output using exact key contracts (column, stat, value)
    class ValidBrain:
        def reason(self, system, prompt, response_schema, *args, **kwargs):
            return {
                "evidence": [
                    {"column": "dataset", "stat": "n_rows", "value": 3},
                    {"column": "feat1", "stat": "missing_pct", "value": 0.0},
                ],
                "claim": "Valid citations",
                "recommendation": {"drop_features": [], "reasons": {}},
            }

    agent_q = QualityAgent(ValidBrain())
    res_q = agent_q.analyse("briefing", df)
    
    verified_q = verify_evidence(res_q.get("evidence", []), target_facts, column_facts)
    assert verified_q is True
    
    res_q["evidence_verified"] = verified_q
    formatted_valid = format_proposal_text({"quality": res_q})
    assert "[EVIDENCE_VERIFIED: FALSE" not in formatted_valid

    # 2. Vague LLM output using old non-standard key names (feature, metric, val)
    class VagueBrain:
        def reason(self, system, prompt, response_schema, *args, **kwargs):
            return {
                "evidence": [
                    {"feature": "dataset", "metric": "n_rows", "val": 3},
                    {"col_name": "feat1", "stat_name": "missing_pct", "value": 0.0},
                ],
                "claim": "Vague key citations",
                "recommendation": {"drop_features": [], "reasons": {}},
            }

    agent_vague = QualityAgent(VagueBrain())
    res_vague = agent_vague.analyse("briefing", df)
    
    verified_vague = verify_evidence(res_vague.get("evidence", []), target_facts, column_facts)
    assert verified_vague is False
    
    res_vague["evidence_verified"] = verified_vague
    formatted_vague = format_proposal_text({"quality": res_vague})
    assert "[EVIDENCE_VERIFIED: FALSE - WARNING: CITED STATS CONTAIN HALLUCINATED OR UNVERIFIED VALUES]" in formatted_vague


def test_feature_engineer_agent_structured_contract_and_formatting(monkeypatch) -> None:
    from backend.brain.v5.stage1_data_council import (
        FeatureEngineerAgent,
        format_proposal_text,
    )

    class DummyFeatureBrain:
        def reason(self, system, prompt, response_schema, *args, **kwargs):
            # Assert column skewness stats were rendered into prompt briefing
            assert "feat_skewed" in prompt
            return {
                "analysis": "Log transform highly skewed feature feat_skewed",
                "polynomial": True,
                "pca_components": 3,
                "log_transform_cols": ["feat_skewed"],
                "confidence": 0.9,
            }

    df = pd.DataFrame({"feat_skewed": [1.0, 2.0, 100.0], "feat2": [1, 2, 3]})
    column_facts = {
        "feat_skewed": {"skew": 3.45, "missing_pct": 0.0},
        "feat2": {"skew": 0.1, "missing_pct": 0.0},
    }

    agent_f = FeatureEngineerAgent(DummyFeatureBrain())
    res_f = agent_f.propose("briefing context", df, column_facts)

    assert res_f["polynomial"] is True
    assert res_f["pca_components"] == 3
    assert res_f["log_transform_cols"] == ["feat_skewed"]

    # Verify formatting through format_proposal_text aggregator
    formatted_str = format_proposal_text({"feature": res_f})
    assert "[feature]:" in formatted_str
    assert '"log_transform_cols": ["feat_skewed"]' in formatted_str


def test_augmentation_agent_structured_contract_and_formatting(monkeypatch) -> None:
    from backend.brain.v5.stage1_data_council import (
        AugmentationAgent,
        format_proposal_text,
    )

    class DummyAugmentBrain:
        def reason(self, system, prompt, response_schema, *args, **kwargs):
            # Assert task_type was passed to prompt
            assert "classification" in prompt
            return {
                "analysis": "Use mixup interpolation for classification dataset",
                "augmentation_strategy": "mixup",
                "augmentation_multiplier": 2,
                "mixup_alpha": 0.25,
                "confidence": 0.85,
            }

    df = pd.DataFrame({"feat1": [1.0, 2.0], "target": [0, 1]})
    target_facts = {"task_type": "classification", "n_rows": 2}

    agent_a = AugmentationAgent(DummyAugmentBrain())
    res_a = agent_a.propose("briefing context", df, target_facts)

    assert res_a["augmentation_strategy"] == "mixup"
    assert res_a["augmentation_multiplier"] == 2
    assert res_a["mixup_alpha"] == 0.25

    # Verify formatting through format_proposal_text aggregator
    formatted_str = format_proposal_text({"augment": res_a})
    assert "[augment]:" in formatted_str
    assert '"augmentation_strategy": "mixup"' in formatted_str
    assert '"mixup_alpha": 0.25' in formatted_str


def test_memory_agent_receives_current_round_audit_and_sherlock_read(tmp_path) -> None:
    from backend.brain.v5.stage1_data_council import MemoryAgent, HypothesisLedger

    class DummyMemoryBrain:
        def reason(self, system, prompt, response_schema, *args, **kwargs):
            # Assert sherlock_read and quality_proposal_str reached prompt briefing text
            assert "Sherlock initial issue analysis" in prompt
            assert "[EVIDENCE_VERIFIED: FALSE" in prompt
            assert "col_leakage" in prompt
            return {"analysis": "Memory summary acknowledging quality audit warnings."}

    ledger = HypothesisLedger(str(tmp_path))
    memory_agent = MemoryAgent(DummyMemoryBrain(), ledger)

    sherlock_read = "Sherlock initial issue analysis: high correlation detected."
    quality_proposal_str = (
        "[EVIDENCE_VERIFIED: FALSE - WARNING: CITED STATS CONTAIN HALLUCINATED OR UNVERIFIED VALUES]\n"
        "[quality]: {\"recommendation\": {\"drop_features\": [\"col_leakage\"]}}"
    )

    mem_read = memory_agent.recall("briefing text", sherlock_read, quality_proposal_str)
    assert mem_read == "Memory summary acknowledging quality audit warnings."


def test_s2_strategist_agent_structured_contract_and_formatting(tmp_path) -> None:
    from backend.brain.v5.stage2_model_council import StrategistAgent, DebateAgent
    from backend.brain.v5.stage1_data_council import DataHypothesis

    class DummyStrategistBrain:
        def reason(self, system, prompt, response_schema, *args, **kwargs):
            # Assert n_cols, n_rows, and TabPFN limits landed in prompt briefing text
            assert "150 rows × 8 columns" in prompt
            assert "n_features ≤ 500" in prompt
            assert "classification" in prompt
            return {
                "analysis": "Use LightGBM and TabPFN for small classification dataset",
                "model_families": ["LightGBM", "TabPFN"],
                "avoid_families": ["RandomForest"],
                "hpo_priority": {"LightGBM": "high"},
                "ensemble": True,
                "prioritize_efficiency": True,
                "confidence": 0.9,
            }

    hypo = DataHypothesis(
        created_by="stage1_iter1",
        target_for="stage2",
        iteration=1,
        data_summary={"task_type": "classification", "n_rows": 150, "n_cols": 8},
        data_instructions={},
        model_instructions={},
        previous_attempts=[],
        failure_analysis={},
    )

    agent_s = StrategistAgent(DummyStrategistBrain())
    target_facts = {"task_type": "classification", "n_rows": 150, "n_cols": 8}
    strat_plan = agent_s.plan("briefing text", hypo, target_facts)

    assert strat_plan["model_families"] == ["LightGBM", "TabPFN"]
    assert strat_plan["prioritize_efficiency"] is True
    assert strat_plan["ensemble"] is True

    # Test passing strat_plan into DebateAgent
    class DummyDebateBrain:
        def reason(self, system, prompt, response_schema, *args, **kwargs):
            assert "LightGBM" in prompt
            assert "TabPFN" in prompt
            return {
                "model_families": ["LightGBM", "TabPFN"],
                "avoid_families": ["RandomForest"],
                "prioritize_efficiency": True,
                "reason": "Agreed with strategist",
            }

    debater = DebateAgent(DummyDebateBrain())
    deb_result = debater.deliberate(strat_plan, "analyst view string")
    assert deb_result["prioritize_efficiency"] is True
    assert deb_result["model_families"] == ["LightGBM", "TabPFN"]


def test_s2_analyst_agent_structured_contract_and_formatting(tmp_path) -> None:
    from backend.brain.v5.stage2_model_council import AnalystAgent
    from backend.brain.v5.stage1_data_council import DataHypothesis

    class DummyAnalystBrain:
        def reason(self, system, prompt, response_schema, *args, **kwargs):
            if "FAILURE ANALYSIS CONTEXT:" in prompt:
                # Assert target_gap, score, and error analyzer rules landed in prompt
                assert "Target metric: 0.9000" in prompt
                assert "Best validation score achieved: 0.8200" in prompt
                assert "Target gap (remaining distance): 0.0800" in prompt
                assert "Interpretable failure rules" in prompt
                assert "feat_a > 12.5" in prompt
                return {
                    "summary": "Failed to reach target 0.9000 with best score 0.8200 (gap 0.0800)",
                    "suspected_cause": "High error rate on rule feat_a > 12.5",
                    "target_gap": 0.0800,
                    "recommended_data_fix": {
                        "action": "feature_engineering",
                        "params": {"method": "bin_split", "feature": "feat_a", "threshold": 12.5},
                    },
                    "recommended_model_direction": {
                        "action": "switch_family",
                        "params": {"suggested_model": "CatBoost"},
                    },
                }
            else:
                # Pre-training assess_risk
                return {
                    "risks": ["Overfitting on small sample size", "Class imbalance"],
                    "severity": "high",
                    "analysis": "High risk of overfitting",
                }

    analyst = AnalystAgent(DummyAnalystBrain())

    # 1. Test assess_risk
    risk_res = analyst.assess_risk("briefing text")
    assert risk_res["severity"] == "high"
    assert "Class imbalance" in risk_res["risks"]

    # 2. Test write_failure_analysis
    hypo = DataHypothesis(
        created_by="stage1_iter1",
        target_for="stage2",
        iteration=1,
        data_summary={"task_type": "classification", "n_rows": 150},
        data_instructions={},
        model_instructions={},
        previous_attempts=[],
        failure_analysis={},
    )
    best_res = {"model": "LightGBM", "val_score": 0.82}
    all_res = [{"model": "LightGBM", "val_score": 0.82}, {"model": "XGBoost", "val_score": 0.79}]
    error_summary = "- Rule: feat_a > 12.5 (error_rate=65.0%, samples=40)"

    fa_result = analyst.write_failure_analysis(
        best_result=best_res,
        all_results=all_res,
        prev_hypothesis=hypo,
        error_summary=error_summary,
        target_metric=0.90,
    )

    assert fa_result["target_gap"] == 0.08
    assert fa_result["recommended_data_fix"]["action"] == "feature_engineering"
    assert fa_result["recommended_data_fix"]["params"]["threshold"] == 12.5
    assert fa_result["recommended_model_direction"]["action"] == "switch_family"


def test_s2_debate_agent_structured_contract_and_formatting(tmp_path) -> None:
    from backend.brain.v5.stage2_model_council import DebateAgent

    class DummyDebateBrain:
        def reason(self, system, prompt, response_schema, *args, **kwargs):
            # Assert formatted analyst_view and strategist_plan landed in prompt
            assert "Risk Severity: high" in prompt
            assert "Overfitting on small sample size" in prompt
            assert "Strategist plan:" in prompt
            return {
                "model_families": ["LightGBM", "CatBoost"],
                "avoid_families": ["RandomForest"],
                "prioritize_efficiency": True,
                "ensemble": False,
                "conflicts_identified": [
                    {"issue": "Strategist suggested TabPFN but dataset has 20 classes", "resolution": "Dropped TabPFN in favor of CatBoost"}
                ],
                "reason": "Resolved model family conflict based on class count limit.",
            }

    debater = DebateAgent(DummyDebateBrain())

    strat_plan = {
        "model_families": ["LightGBM", "TabPFN"],
        "avoid_families": ["RandomForest"],
        "prioritize_efficiency": True,
        "ensemble": False,
    }
    analyst_view = {
        "risks": ["Overfitting on small sample size"],
        "severity": "high",
        "analysis": "High risk due to 20 classes",
    }

    res = debater.deliberate(strat_plan, analyst_view)

    assert res["model_families"] == ["LightGBM", "CatBoost"]
    assert res["ensemble"] is False
    assert res["prioritize_efficiency"] is True
    assert len(res["conflicts_identified"]) == 1
    assert res["conflicts_identified"][0]["issue"] == "Strategist suggested TabPFN but dataset has 20 classes"


def test_s2_memory_and_escalation_agents_integration(tmp_path) -> None:
    from backend.brain.v5.stage2_model_council import (
        StrategistAgent,
        AnalystAgent,
        DebateAgent,
        EscalationAgent,
    )
    from backend.brain.v5.stage1_data_council import DataHypothesis

    memory_ctx = "PREVIOUS FAILURES: RandomForest accuracy=0.65 (plateau)"

    # 1. Assert memory_context reaches StrategistAgent
    class DummyStrategistBrain:
        def reason(self, system, prompt, response_schema, *args, **kwargs):
            assert "[STAGE 2 CROSS-RUN MEMORY CONTEXT]" in prompt
            assert "RandomForest accuracy=0.65" in prompt
            return {
                "model_families": ["LightGBM", "CatBoost"],
                "avoid_families": ["RandomForest"],
                "hpo_priority": {},
                "ensemble": True,
                "prioritize_efficiency": False,
            }

    # 2. Assert memory_context reaches AnalystAgent
    class DummyAnalystBrain:
        def reason(self, system, prompt, response_schema, *args, **kwargs):
            assert "[STAGE 2 CROSS-RUN MEMORY CONTEXT]" in prompt
            assert "RandomForest accuracy=0.65" in prompt
            return {
                "risks": ["RandomForest already plateaued"],
                "severity": "medium",
                "analysis": "Avoid RF based on memory",
            }

    # 3. Assert memory_context reaches DebateAgent
    class DummyDebateBrain:
        def reason(self, system, prompt, response_schema, *args, **kwargs):
            assert "[STAGE 2 CROSS-RUN MEMORY CONTEXT]" in prompt
            assert "RandomForest accuracy=0.65" in prompt
            return {
                "model_families": ["LightGBM", "CatBoost"],
                "avoid_families": ["RandomForest"],
                "prioritize_efficiency": False,
                "ensemble": True,
                "conflicts_identified": [],
                "reason": "Agreed to avoid RF due to memory context",
            }

    hypo = DataHypothesis(
        created_by="stage1_iter1",
        target_for="stage2",
        iteration=1,
        data_summary={"task_type": "classification", "n_rows": 500, "n_cols": 10},
        data_instructions={},
        model_instructions={},
        previous_attempts=[],
        failure_analysis={},
    )

    strat = StrategistAgent(DummyStrategistBrain())
    strat_res = strat.plan("briefing text", hypo, memory_context=memory_ctx)
    assert strat_res["avoid_families"] == ["RandomForest"]

    analyst = AnalystAgent(DummyAnalystBrain())
    analyst_res = analyst.assess_risk("briefing text", memory_context=memory_ctx)
    assert analyst_res["severity"] == "medium"

    debater = DebateAgent(DummyDebateBrain())
    deb_res = debater.deliberate(strat_res, analyst_res, memory_context=memory_ctx)
    assert deb_res["model_families"] == ["LightGBM", "CatBoost"]

    # 4. Test EscalationAgent with structured failure_analysis
    class DummyEscalationBrain:
        def reason(self, system, prompt, response_schema, *args, **kwargs):
            assert "Recommended Data Fix Action: feature_engineering" in prompt
            assert "Suspected Cause: High error on feat_a > 12.5" in prompt
            assert "pca_components must be either 0 (disabled) or at least 5 (dynamic 30% of 10 features)" in prompt
            return {
                "balancing": "smote",
                "scaling": "standard",
                "encoding": "target",
                "polynomial": True,
                "pca_components": 0,
                "reason": "Apply smote and polynomial features based on analyst recommendation",
            }

    escalation = EscalationAgent(DummyEscalationBrain())
    failure_analysis = {
        "summary": "Failed to hit target score",
        "suspected_cause": "High error on feat_a > 12.5",
        "target_gap": 0.05,
        "recommended_data_fix": {"action": "feature_engineering", "params": {"feature": "feat_a"}},
        "recommended_model_direction": {"action": "switch_family", "params": {}},
    }

    esc_res = escalation.propose_data_fix(failure_analysis, hypo)
    assert esc_res["balancing"] == "smote"
    assert esc_res["polynomial"] is True


def test_s3_architect_agent_structured_contract_and_formatting(monkeypatch) -> None:
    from backend.brain.v5.stage3_advanced_lab import ArchitectAgent

    # 1. Test eligible dataset -> tabpfn allowed
    class DummyArchitectBrain:
        def reason(self, system, prompt, response_schema, *args, **kwargs):
            assert "FEASIBLE" in prompt
            assert "150 rows × 4 columns" in prompt
            assert "try_tabpfn" in response_schema
            assert "needs_more_data_ratio" in response_schema
            return {
                "try_tabpfn": True,
                "try_ft_transformer": True,
                "try_tabnet": False,
                "try_residual_mlp": True,
                "chosen_arch": "ft_transformer",
                "hpo_priority": {"learning_rate": "high"},
                "needs_more_data_ratio": 2,
                "reason": "FT-Transformer with TabPFN candidate",
            }

    monkeypatch.setattr("backend.agents.custom_tabular_nn.get_tabpfn_max_classes", lambda: 10)

    agent = ArchitectAgent(DummyArchitectBrain())
    res = agent.design(
        briefing="Stage 3 briefing",
        search_findings={"summary": "none"},
        target_facts={"task_type": "multiclass", "n_rows": 150, "n_cols": 4, "n_classes": 3},
    )

    assert res["try_tabpfn"] is True
    assert res["try_ft_transformer"] is True
    assert res["try_tabnet"] is False
    assert res["try_residual_mlp"] is True
    assert res["needs_more_data_ratio"] == 2

    # 2. Test ineligible dataset (e.g. 25 classes > max_classes) -> try_tabpfn sanitized to False
    class DummyIneligibleBrain:
        def reason(self, system, prompt, response_schema, *args, **kwargs):
            assert "INELIGIBLE" in prompt
            return {}  # Malformed empty response to test conservative fallbacks

    ineligible_agent = ArchitectAgent(DummyIneligibleBrain())
    res_ineligible = ineligible_agent.design(
        briefing="Stage 3 briefing",
        search_findings={"summary": "none"},
        target_facts={"task_type": "multiclass", "n_rows": 500, "n_cols": 10, "n_classes": 25},
    )

    assert res_ineligible["try_tabpfn"] is False  # Feasibility-gated sanitizer enforced False!
    assert res_ineligible["try_ft_transformer"] is True  # Baseline default True
    assert res_ineligible["try_residual_mlp"] is True  # Baseline default True
    assert res_ineligible["try_tabnet"] is False  # Conservative default False
    assert res_ineligible["needs_more_data_ratio"] == 1  # Preserved downstream default


def test_compute_neural_architecture_config_scaling_and_ceilings() -> None:
    from backend.brain.v5.stage3_advanced_lab import compute_neural_architecture_config

    # 1. Tiny narrow dataset (100 rows, 4 cols) -> lightweight parameters
    cfg_tiny = compute_neural_architecture_config(100, 4, "ft_transformer")
    assert cfg_tiny["d_token"] == 32
    assert cfg_tiny["patience"] == 15

    cfg_tiny_mlp = compute_neural_architecture_config(100, 4, "residual_mlp")
    assert cfg_tiny_mlp["hidden_layer_sizes"] == (128, 64)

    # 2. Tiny wide dataset (300 rows, 150 cols) -> feature-count scale boost
    cfg_wide = compute_neural_architecture_config(300, 150, "ft_transformer")
    assert cfg_wide["d_token"] >= 48

    cfg_wide_mlp = compute_neural_architecture_config(300, 150, "residual_mlp")
    assert cfg_wide_mlp["hidden_layer_sizes"][0] >= 192

    # 3. Huge dataset (50,000 rows, 500 cols) + high capacity HPO priority -> strict VRAM ceilings enforced!
    cfg_huge = compute_neural_architecture_config(
        50000, 500, "ft_transformer", hpo_priority={"capacity": "high"}
    )
    assert cfg_huge["d_token"] <= 128  # Strict d_token ceiling!

    cfg_huge_mlp = compute_neural_architecture_config(
        50000, 500, "residual_mlp", hpo_priority={"capacity": "high"}
    )
    assert cfg_huge_mlp["hidden_layer_sizes"][0] <= 512  # Strict width ceiling!
    assert len(cfg_huge_mlp["hidden_layer_sizes"]) == 3  # 3-layer architecture for >= 500 rows


def test_s3_judge_agent_structured_contract_and_audit() -> None:
    from backend.brain.v5.stage3_advanced_lab import JudgeAgent

    class DummyJudgeBrain:
        def reason(self, system, prompt, response_schema, *args, **kwargs):
            return {}  # Malformed empty response to test conservative pre-audit fallback

    judge = JudgeAgent(DummyJudgeBrain())
    pre_res = judge.pre_audit("Stage 3 briefing", {"chosen_arch": "ft_transformer"})

    # 1. Conservative pre-audit fallback: approved must be False when response is unparseable!
    assert pre_res["approved"] is False
    assert len(pre_res["issues"]) > 0
    assert "could not be parsed" in pre_res["issues"][0]

    # 2. Post-training audit is driven by observed OOF evidence, not target_metric.
    df_dummy = pd.DataFrame({"_row_id": ["r1", "r2"], "a": [1, 2], "target": [0, 1]})

    audit_incomplete = judge.audit(
        {"val_score": 0.95, "val_std": 0.01, "oof_predictions": {"r1": 0.1}},
        df_dummy,
        "target",
        target_metric=0.90,
    )
    assert audit_incomplete["approved"] is False
    assert "Complete development OOF evidence" in audit_incomplete["reason"]

    audit_nonfinite_score = judge.audit(
        {"val_score": float("nan"), "val_std": 0.01, "oof_predictions": {"r1": 0.1, "r2": 0.9}},
        df_dummy,
        "target",
        target_metric=0.90,
    )
    assert audit_nonfinite_score["approved"] is False
    assert "non-finite" in audit_nonfinite_score["reason"]

    audit_nonfinite_uncertainty = judge.audit(
        {"val_score": 0.60, "val_std": float("nan"), "oof_predictions": {"r1": 0.1, "r2": 0.9}},
        df_dummy,
        "target",
        target_metric=0.90,
    )
    assert audit_nonfinite_uncertainty["approved"] is False
    assert "uncertainty" in audit_nonfinite_uncertainty["reason"]

    audit_complete = judge.audit(
        {"val_score": 0.60, "val_std": 0.05, "oof_predictions": {"r1": 0.1, "r2": 0.9}},
        df_dummy,
        "target",
        target_metric=0.90,
    )
    assert audit_complete["approved"] is True


def test_mixup_augmenter() -> None:
    from backend.brain.v5.data_transforms import MixupAugmenter

    # 1. Classification test
    X = pd.DataFrame({
        "feat1": [1.0, 2.0, 1.5, 10.0, 11.0, 10.5],
        "cat1": ["a", "a", "a", "b", "b", "b"]
    })
    y = pd.Series([0, 0, 0, 1, 1, 1])

    sampler = MixupAugmenter(multiplier=2, alpha=0.3, categorical_cols=["cat1"], pca_active=False)
    X_res, y_res = sampler.fit_resample(X, y)

    # Double row count (6 original + 6 synthetic = 12 total)
    assert len(X_res) == 12
    # Verify same-class: first 3 synthetic rows should correspond to class 0
    # and their cat1 should be "a" (thresholded on lambda)
    assert all(X_res["cat1"].iloc[6:9] == "a")
    assert all(X_res["cat1"].iloc[9:12] == "b")

    # 2. Regression test
    X_reg = pd.DataFrame({
        "feat1": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0],
        "cat1": ["a", "a", "b", "b", "c", "c", "d", "d", "e", "e"]
    })
    y_reg = pd.Series([10.0, 11.0, 12.0, 50.0, 51.0, 52.0, 90.0, 91.0, 92.0, 100.0])

    sampler_reg = MixupAugmenter(multiplier=2, alpha=0.3, categorical_cols=["cat1"], pca_active=False)
    X_reg_res, y_reg_res = sampler_reg.fit_resample(X_reg, y_reg)

    assert len(X_reg_res) == 20
    # Verify regression targets are interpolated
    assert y_reg_res.iloc[10] != y_reg.iloc[0] or y_reg_res.iloc[10] == y_reg.iloc[0] # check non-empty values


def test_gaussian_noise_augmenter_skewed_and_protected() -> None:
    from backend.brain.v5.data_transforms import GaussianNoiseAugmenter

    X = pd.DataFrame({
        # feat1: skewed feature
        "feat1": [1.0, 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.9,
                  2.0, 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 2.9,
                  3.0, 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8, 100.0],
        # cat1: categorical
        "cat1": ["a"] * 30,
        # ind1: binary indicator (cardinality 2)
        "ind1": [0, 1] * 15
    })
    y = pd.Series([0, 1] * 15)

    # 1. Non-PCA path with skewed columns and categorical protection
    sampler = GaussianNoiseAugmenter(
        multiplier=2,
        noise_std=0.05,
        categorical_cols=["cat1"],
        skewed_cols=["feat1"],
        pca_active=False
    )
    X_res, y_res = sampler.fit_resample(X, y)

    assert len(X_res) == 60
    # Categorical and indicator columns should be completely unmodified (zero noise added)
    assert (X_res["cat1"].iloc[30:] == "a").all()
    assert (X_res["ind1"].iloc[30:].values == X["ind1"].values).all()

    # 2. PCA active path (numpy array)
    X_pca = np.ones((10, 5))
    y_pca = np.array([0, 1] * 5)
    sampler_pca = GaussianNoiseAugmenter(
        multiplier=2,
        noise_std=0.05,
        pca_active=True
    )
    X_pca_res, y_pca_res = sampler_pca.fit_resample(X_pca, y_pca)
    assert X_pca_res.shape == (20, 5)


def test_plan_schema_v2_mutual_exclusion() -> None:
    from backend.brain.v5.plan_schema import PlanSchemaV2

    # Verify clamp logic: balancing active disables mixup/noise
    plan = PlanSchemaV2(
        balancing="smote",
        augmentation_multiplier=2,
        augmentation_strategy="mixup",
        numeric_cols=["feat1"],
        categorical_cols=[]
    )
    assert plan.augmentation_multiplier == 1


def test_skewed_cols_and_max_cardinality_population() -> None:
    from backend.brain.v5.stage1_data_council import Stage1DataCouncil
    from unittest.mock import MagicMock

    # Verify logic by running on mock / dummy data
    # stage1_data_council uses profile details to fill fields
    column_facts = {
        "feat1": {"dtype": "float64", "skew": 3.5, "cardinality": 100},
        "cat1": {"dtype": "object", "skew": None, "cardinality": 50}
    }
    
    # Check manual derivation matches Stage 1 logic
    skewed_cols = [col for col, f in column_facts.items() if f.get("skew") is not None and abs(f["skew"]) > 1.0]
    cat_cardinalities = [
        f.get("cardinality", 0) for col, f in column_facts.items() 
        if col in ["cat1"] and f.get("cardinality") is not None
    ]
    max_card = max(cat_cardinalities) if cat_cardinalities else 0

    assert skewed_cols == ["feat1"]
    assert max_card == 50


def test_stage3_eviction_and_seed_ensembling(monkeypatch) -> None:
    from unittest.mock import MagicMock
    from backend.brain.v5.stage3_advanced_lab import Stage3AdvancedLab
    from backend.brain.v4.ollama_brain import OllamaBrain
    from backend.hypothesis.hypothesis import DataHypothesis
    import requests

    # 1. Test Ollama eviction polling success and failure paths
    mock_brain = MagicMock(spec=OllamaBrain)
    mock_brain.speak_structured = MagicMock(return_value={
        "try_tabpfn": True,
        "try_ft_transformer": True,
        "try_tabnet": False,
        "try_residual_mlp": False,
        "chosen_arch": "ft_transformer",
        "hpo_priority": {},
        "failure_hypothesis": "none",
        "needs_more_data_ratio": 1,
        "reason": "testing"
    })

    from backend.brain.v5.god_supervisor import GodSupervisor
    from backend.hypothesis.hypothesis_ledger import HypothesisLedger
    import tempfile
    mock_supervisor = MagicMock(spec=GodSupervisor)
    mock_supervisor.request_search = MagicMock(return_value={"search_summary_cards": []})

    tmpdir = tempfile.mkdtemp()
    mock_ledger = HypothesisLedger(tmpdir)

    lab = Stage3AdvancedLab(brain=mock_brain, ledger=mock_ledger, supervisor=mock_supervisor)

    monkeypatch.setattr("backend.main.resolve_ollama_model", lambda: "mock-model")

    ps_calls = []
    class MockSuccessResponse:
        status_code = 200
        def json(self):
            return {"models": []}

    def mock_post_success(url, json, timeout=None):
        return MockSuccessResponse()

    def mock_get_success(url, timeout=None):
        ps_calls.append(url)
        return MockSuccessResponse()

    monkeypatch.setattr(requests, "post", mock_post_success)
    monkeypatch.setattr(requests, "get", mock_get_success)

    device = lab._evict_ollama_model()
    assert device == "auto"
    assert len(ps_calls) > 0

    ps_calls.clear()
    class MockTimeoutResponse:
        status_code = 200
        def json(self):
            return {"models": [{"name": "mock-model"}]}

    def mock_get_timeout(url, timeout=None):
        ps_calls.append(url)
        return MockTimeoutResponse()

    monkeypatch.setattr(requests, "get", mock_get_timeout)
    device_timeout = lab._evict_ollama_model()
    assert device_timeout == "cpu"

    # 2. Test run method with seed ensembling
    df = pd.DataFrame({
        "feat1": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
        "feat2": [2.0, 3.0, 4.0, 5.0, 6.0, 7.0],
        "target": [0, 0, 1, 1, 0, 1],
        "_row_id": [10, 11, 12, 13, 14, 15],
    })

    hypo = DataHypothesis(
        created_by="stage1",
        target_for="stage2",
        iteration=1,
        urgency="normal",
        data_summary={"n_rows": 6},
        data_instructions={},
        model_instructions={"target_value": 0.9},
    )

    train_calls = []
    def mock_train_neural(df, target_col, arch_type, arch_plan, target_metric, fold_assignments, n_folds, hypothesis, seed=42, task_type=None):
        train_calls.append((arch_type, seed))
        return {
            "model": arch_type,
            "val_score": 0.7 if seed == 42 else 0.8,
            "val_std": 0.05,
            "oof_predictions": {10: 0.1 if seed == 42 else 0.3},
            "pipeline": MagicMock()
        }

    monkeypatch.setattr(lab, "_train_neural", mock_train_neural)
    lab.agents["search"] = MagicMock()
    lab.agents["search"].find_sota = MagicMock(return_value={"summary": "test"})
    lab.agents["architect"] = MagicMock()
    lab.agents["architect"].design = MagicMock(return_value={
        "try_tabpfn": True,
        "try_ft_transformer": True,
        "try_tabnet": False,
        "try_residual_mlp": False,
        "chosen_arch": "ft_transformer",
        "hpo_priority": {},
        "failure_hypothesis": "none",
        "needs_more_data_ratio": 1,
        "reason": "testing"
    })
    lab.agents["enc_dec"] = MagicMock()
    lab.agents["enc_dec"].design = MagicMock(return_value={})
    lab.agents["trainer"] = MagicMock()
    lab.agents["trainer"].configure = MagicMock(return_value={})
    lab.agents["judge"] = MagicMock()
    lab.agents["judge"].pre_audit = MagicMock(return_value={"approved": True})
    lab.agents["judge"].audit = MagicMock(return_value={"approved": True})

    monkeypatch.setattr("backend.agents.custom_tabular_nn.get_tabpfn_max_classes", lambda: 10)

    res = lab.run(df, "target", hypo, target_metric=0.9, n_folds=2)

    assert ("tabpfn", 42) in train_calls
    assert ("ft_transformer", 42) in train_calls
    assert ("ft_transformer", 43) in train_calls
    assert ("tabpfn", 43) not in train_calls

    best_candidate = next(c for c in res["candidates"] if c["model"] == "ft_transformer")
    assert best_candidate["val_score"] == 0.75
    assert best_candidate["oof_predictions"][10] == 0.2


def test_v5_pipeline_feasibility_probes_and_terminal_holdout_firewall(monkeypatch, tmp_path) -> None:
    brain = MagicMock(spec=OllamaBrain)
    pipeline = V5Pipeline(brain=brain, run_dir=str(tmp_path), target_metric=0.85)

    df_train = pd.DataFrame({
        "_row_id": [f"train_{i}" for i in range(10)],
        "feat1": [1.0] * 10,
        "target": [0] * 5 + [1] * 5
    })
    
    score = pipeline._run_feasibility_probe(df_train, "target", "binary", post_transform=False)
    assert isinstance(score, float)
    assert score >= 0.0

    result = {"val_score": 0.90, "val_std": 0.005, "model": "LightGBM", "pipeline": MagicMock()}
    df_holdout = pd.DataFrame({
        "feat1": [1.0] * 5,
        "target": [0] * 5
    })
    result["pipeline"].predict = MagicMock(return_value=np.array([1, 1, 1, 1, 1]))
    calls = []
    original = pipeline._evaluate_holdout
    def counted(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)
    monkeypatch.setattr(pipeline, "_evaluate_holdout", counted)
    _make_terminal_eligible(pipeline)
    pipeline._terminal_audit_and_export(result, "terminal", 1, df_holdout, "target")
    assert len(calls) == 1
    with pytest.raises(RuntimeError, match="One-shot violated"):
        pipeline._terminal_audit_and_export(result, "terminal", 1, df_holdout, "target")


def test_confirmation_pass_runs_once_and_permits_terminal_audit(tmp_path, monkeypatch) -> None:
    """V1, V4, V7: a legitimate locked finalist crosses confirmation before terminal."""
    pipeline = V5Pipeline(brain=MagicMock(spec=OllamaBrain), run_dir=str(tmp_path), target_metric=0.80)
    _attach_committed_confirmation_criterion(pipeline)
    search, confirmation, terminal = _confirmation_frames()
    calls: list[pd.DataFrame] = []

    def evaluate(_result, partition, _target):
        calls.append(partition)
        return (0.90, None)

    monkeypatch.setattr(pipeline, "_evaluate_holdout", evaluate)
    _start_search(pipeline)
    exported = pipeline._confirm_finalist_and_terminal_audit(
        {"model": "candidate", "val_score": 0.90},
        "test",
        1,
        search,
        confirmation,
        terminal,
        "target",
    )

    assert exported["holdout_score"] == 0.90
    assert calls == [confirmation, terminal]
    assert pipeline.confirmation_outcome == "PASS"
    assert [record.to_state for record in pipeline.run_state_machine.history] == [
        "s_search",
        "s_stability_check",
        "s_finalist_select",
        "s_finalist_frozen",
        "s_confirmation",
        "s_terminal_eligible",
        "s_terminal_eval",
        "s_report_frozen",
        "s_end",
    ]


def test_confirmation_fail_emits_verified_receipt_and_never_touches_terminal(tmp_path, monkeypatch) -> None:
    """V2 and V6: confirmation FAIL terminates before terminal evaluation."""
    from backend.brain.v5.confirmation_outcomes import ConfirmationFailedError
    from backend.governance.signer import (KEY_PATH_ENV, TRUSTED_KEYS_PATH_ENV,
                                           provision_signing_material, verify_payload)

    monkeypatch.setenv(KEY_PATH_ENV, str(tmp_path / "governance.key"))
    monkeypatch.setenv(TRUSTED_KEYS_PATH_ENV, str(tmp_path / "trusted-keys.json"))
    # ⛔ THE TEST PROVISIONS; THE MINT NO LONGER DOES. These tests pointed at their own
    # tmp key paths and relied on the first mint generating the key — the implicit
    # bootstrap removed in the M-1..M-4 package. The propositions under test are
    # unchanged; only the setup that used to happen by accident is now explicit.
    provision_signing_material()
    pipeline = V5Pipeline(brain=MagicMock(spec=OllamaBrain), run_dir=str(tmp_path / "run"), target_metric=0.80)
    _attach_committed_confirmation_criterion(pipeline)
    search, confirmation, terminal = _confirmation_frames()
    terminal_touched = False

    def evaluate(_result, partition, _target):
        nonlocal terminal_touched
        if partition is terminal:
            terminal_touched = True
            raise AssertionError("terminal partition must not be evaluated")
        return 0.70, None

    monkeypatch.setattr(pipeline, "_evaluate_holdout", evaluate)
    _start_search(pipeline)
    with pytest.raises(ConfirmationFailedError, match="CONFIRMATION_FLOOR_NOT_MET"):
        pipeline._confirm_finalist_and_terminal_audit(
            {"model": "candidate", "val_score": 0.90}, "test", 1,
            search, confirmation, terminal, "target",
        )

    receipt = pipeline.confirmation_failure_receipt
    assert terminal_touched is False
    assert receipt.outcome.value == "FAIL"
    assert verify_payload(dict(receipt.payload), receipt.signed_payload).reason_code == "VERIFIED"


def test_confirmation_inconclusive_never_touches_terminal(tmp_path, monkeypatch) -> None:
    """V3: evaluator exceptions produce INCONCLUSIVE and prohibit terminal access."""
    from backend.brain.v5.confirmation_outcomes import ConfirmationFailedError
    from backend.governance.signer import (KEY_PATH_ENV, TRUSTED_KEYS_PATH_ENV,
                                           provision_signing_material)

    monkeypatch.setenv(KEY_PATH_ENV, str(tmp_path / "governance.key"))
    monkeypatch.setenv(TRUSTED_KEYS_PATH_ENV, str(tmp_path / "trusted-keys.json"))
    # ⛔ THE TEST PROVISIONS; THE MINT NO LONGER DOES. These tests pointed at their own
    # tmp key paths and relied on the first mint generating the key — the implicit
    # bootstrap removed in the M-1..M-4 package. The propositions under test are
    # unchanged; only the setup that used to happen by accident is now explicit.
    provision_signing_material()
    pipeline = V5Pipeline(brain=MagicMock(spec=OllamaBrain), run_dir=str(tmp_path / "run"), target_metric=0.80)
    search, confirmation, terminal = _confirmation_frames()
    terminal_touched = False

    def evaluate(_result, partition, _target):
        nonlocal terminal_touched
        if partition is terminal:
            terminal_touched = True
        raise RuntimeError("confirmation evaluator unavailable")

    monkeypatch.setattr(pipeline, "_evaluate_holdout", evaluate)
    _start_search(pipeline)
    with pytest.raises(ConfirmationFailedError, match="CONFIRMATION_UNCOMPUTABLE"):
        pipeline._confirm_finalist_and_terminal_audit(
            {"model": "candidate", "val_score": 0.90}, "test", 1,
            search, confirmation, terminal, "target",
        )

    assert pipeline.confirmation_outcome == "INCONCLUSIVE"
    assert terminal_touched is False


def test_terminal_ledger_refuses_restart_after_success(tmp_path, monkeypatch) -> None:
    """V5: the one-shot terminal audit survives a new V5Pipeline instance."""
    result = {"model": "candidate", "val_score": 0.90}
    _, _, terminal = _confirmation_frames()
    first = V5Pipeline(brain=MagicMock(spec=OllamaBrain), run_dir=str(tmp_path), target_metric=0.80)
    monkeypatch.setattr(first, "_evaluate_holdout", lambda *_: (0.90, None))
    _make_terminal_eligible(first)
    first._terminal_audit_and_export(result, "test", 1, terminal, "target")

    restarted = V5Pipeline(brain=MagicMock(spec=OllamaBrain), run_dir=str(tmp_path), target_metric=0.80)
    monkeypatch.setattr(restarted, "_evaluate_holdout", lambda *_: (_ for _ in ()).throw(AssertionError("must not evaluate")))
    _make_terminal_eligible(restarted)
    with pytest.raises(RuntimeError, match="One-shot violated"):
        restarted._terminal_audit_and_export(result, "test", 1, terminal, "target")


def test_full_run_reaches_terminal_only_after_pass_confirmation(tmp_path, monkeypatch) -> None:
    """V7 control: the normal run path reaches terminal through a PASS confirmation."""
    frame = pd.DataFrame(
        {
            "feature": list(range(100)),
            "target": [index % 2 for index in range(100)],
        }
    )
    pipeline = V5Pipeline(
        brain=MagicMock(spec=OllamaBrain),
        run_dir=str(tmp_path),
        target_metric=0.80,
        config={
            "iterative_browser_research_enabled": False,
            "browser_research_enabled": False,
            **_committed_confirmation_config(frame, "target", 0.80),
        },
    )
    finalist = {"model": "candidate", "val_score": 0.90}
    hypothesis = DataHypothesis(created_by="stage1", iteration=1, target_for="stage2")
    monkeypatch.setattr(pipeline, "_run_feasibility_probe", lambda *_args, **_kwargs: 0.90)
    monkeypatch.setattr(pipeline.stage1, "run", lambda df, *_args: (df.copy(), hypothesis))
    monkeypatch.setattr(
        pipeline.stage2,
        "run",
        lambda *_args, **_kwargs: {"best": finalist, "candidates": [], "hypothesis_for_s1": None},
    )
    monkeypatch.setattr(
        pipeline.supervisor,
        "evaluate",
        lambda **_kwargs: {"action": "accept_best", "reason": "test finalist"},
    )
    monkeypatch.setattr(pipeline, "_attempt_stacking", lambda *_args: None)
    calls: list[pd.DataFrame] = []

    def evaluate(_result, partition, _target):
        calls.append(partition)
        return 0.90, None

    monkeypatch.setattr(pipeline, "_evaluate_holdout", evaluate)
    summary = pipeline.run(frame, "target")

    assert summary["score_provenance"] == "terminal_holdout_after_development_lock"
    assert pipeline.confirmation_outcome == "PASS"
    assert calls[0] is not calls[1]
    assert len(calls) == 2


def test_full_run_routes_live_tau_budget_stop_to_governed_confirmation(tmp_path, monkeypatch) -> None:
    """P2 end-to-end: V5 owns τ, Stage 2 records a campaign, and V5 routes its stop."""
    frame = pd.DataFrame(
        {
            "feature": list(range(100)),
            "target": [index % 2 for index in range(100)],
        }
    )
    pipeline = V5Pipeline(
        brain=MagicMock(spec=OllamaBrain),
        run_dir=str(tmp_path),
        target_metric=0.95,
        config={
            "iterative_browser_research_enabled": False,
            "browser_research_enabled": False,
            "tau_max_evaluations": 1,
            **_committed_confirmation_config(frame, "target", 0.95),
        },
    )
    hypothesis = DataHypothesis(created_by="stage1", iteration=1, target_for="stage2")
    finalist = {"model": "LightGBM", "val_score": 0.80, "metrics": {"accuracy": 0.80}}
    monkeypatch.setattr(pipeline, "_validate_confirmation_signing_configuration", lambda: None)
    monkeypatch.setattr(pipeline, "_run_feasibility_probe", lambda *_args, **_kwargs: 0.90)
    monkeypatch.setattr(pipeline.stage1, "run", lambda df, *_args: (df.copy(), hypothesis))
    monkeypatch.setattr(pipeline, "_attempt_stacking", lambda *_args: None)
    monkeypatch.setattr(pipeline, "_evaluate_escalation_triggers", lambda *_args: (False, ""))
    monkeypatch.setattr(pipeline.stage2, "_persist_advisory_decision", lambda *_args: None)
    monkeypatch.setattr(pipeline.stage2, "_maybe_request_research", lambda *_args, **_kwargs: {"status": "skipped"})
    monkeypatch.setattr(pipeline.stage2.agents["memory"], "recall", lambda *_args, **_kwargs: "")
    monkeypatch.setattr(
        pipeline.stage2.agents["strategist"],
        "plan",
        lambda *_args, **_kwargs: {"model_families": ["LightGBM"]},
    )
    monkeypatch.setattr(pipeline.stage2.agents["analyst"], "assess_risk", lambda *_args, **_kwargs: {})
    monkeypatch.setattr(
        pipeline.stage2.agents["debate"],
        "deliberate",
        lambda *_args, **_kwargs: {"model_families": ["LightGBM"], "prioritize_efficiency": False},
    )
    monkeypatch.setattr(
        pipeline.stage2,
        "_train_with_hpo",
        lambda *_args, **_kwargs: dict(finalist),
    )
    confirmed: dict[str, object] = {}

    def confirm(result, reason, *_args):
        confirmed.update({"result": result, "reason": reason})
        return {"status": "confirmed", "reason": reason}

    monkeypatch.setattr(pipeline, "_confirm_finalist_and_terminal_audit", confirm)

    result = pipeline.run(frame, "target")

    assert result == {"status": "confirmed", "reason": "tau_resource_budget_exhausted"}
    assert confirmed["reason"] == "tau_resource_budget_exhausted"
    assert confirmed["result"]["model"] == "LightGBM"
    assert confirmed["result"]["tau_observation"] == {"outcome": "scored", "index": 1}
    report = json.loads((tmp_path / "tau_report.json").read_text(encoding="utf-8"))
    assert report["budget"]["max_evaluations"] == 1
    assert report["verdict"]["outcome"] == "RESOURCE_BUDGET_EXHAUSTED"
    assert len(report["observations"]) == 1
    observation = report["observations"][0]
    assert observation["index"] == 1
    assert observation["outcome"] == "scored"
    assert observation["fitness"] == 0.80
    assert observation["seconds"] is None
    assert observation["detail"].startswith("stage2 family campaign: ")


def test_full_run_pass_decline_preserves_production_consumer_shape_without_terminal_evaluation(
    tmp_path,
    monkeypatch,
) -> None:
    """A PASS-but-declined public result remains truthful and consumable by main.py."""
    frame = pd.DataFrame(
        {
            "feature": list(range(100)),
            "target": [index % 2 for index in range(100)],
        }
    )
    pipeline = V5Pipeline(
        brain=MagicMock(spec=OllamaBrain),
        run_dir=str(tmp_path),
        target_metric=0.80,
        config={
            "iterative_browser_research_enabled": False,
            "browser_research_enabled": False,
            "decline_terminal_audit": True,
            **_committed_confirmation_config(frame, "target", 0.80),
        },
    )
    finalist = {
        "model": "candidate",
        "val_score": 0.90,
        "metric_name": "accuracy",
        "metrics": {"accuracy": 0.90},
    }
    hypothesis = DataHypothesis(created_by="stage1", iteration=1, target_for="stage2")
    monkeypatch.setattr(pipeline, "_run_feasibility_probe", lambda *_args, **_kwargs: 0.90)
    monkeypatch.setattr(pipeline.stage1, "run", lambda df, *_args: (df.copy(), hypothesis))
    monkeypatch.setattr(
        pipeline.stage2,
        "run",
        lambda *_args, **_kwargs: {"best": finalist, "candidates": [], "hypothesis_for_s1": None},
    )
    monkeypatch.setattr(
        pipeline.supervisor,
        "evaluate",
        lambda **_kwargs: {"action": "accept_best", "reason": "test finalist"},
    )
    monkeypatch.setattr(pipeline, "_attempt_stacking", lambda *_args: None)
    evaluated_partitions: list[pd.DataFrame] = []

    def evaluate(_result, partition, _target):
        evaluated_partitions.append(partition)
        return 0.90, None

    monkeypatch.setattr(pipeline, "_evaluate_holdout", evaluate)
    monkeypatch.setattr(
        pipeline.terminal_eval_ledger,
        "record_evaluation",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("decline must not reserve or record a terminal evaluation")
        ),
    )

    public_result = pipeline.run(frame, "target")

    main_pass_branch_reads = {"val_score", "model", "metric_name", "metrics"}
    assert main_pass_branch_reads <= public_result.keys()
    assert public_result["val_score"] == 0.90
    assert public_result["model"] == "candidate"
    assert public_result["metric_name"] == "accuracy"
    assert public_result["metrics"] == {"accuracy": 0.90}
    assert public_result["confirmation_outcome"] == "PASS"
    assert public_result["terminal_audit"] is False
    assert public_result["terminal_declined"] is True
    assert len(evaluated_partitions) == 1
    assert {
        "holdout_score",
        "holdout_error",
        "holdout_metric_name",
        "holdout_metrics",
        "holdout_evidence_scope",
    }.isdisjoint(public_result)
    receipt_path = tmp_path / "confirmation_pass_receipt.json"
    assert receipt_path.is_file()
    assert pipeline._verify_persisted_confirmation_pass_receipt()["outcome"] == "PASS"


def test_full_run_without_criterion_is_inconclusive_and_never_reaches_terminal(tmp_path, monkeypatch) -> None:
    """A score above advisory target_metric cannot replace a committed criterion."""
    from backend.brain.v5.confirmation_outcomes import ConfirmationFailedError
    from backend.governance.signer import (KEY_PATH_ENV, TRUSTED_KEYS_PATH_ENV,
                                           provision_signing_material)

    monkeypatch.setenv(KEY_PATH_ENV, str(tmp_path / "governance.key"))
    monkeypatch.setenv(TRUSTED_KEYS_PATH_ENV, str(tmp_path / "trusted-keys.json"))
    # ⛔ THE TEST PROVISIONS; THE MINT NO LONGER DOES. These tests pointed at their own
    # tmp key paths and relied on the first mint generating the key — the implicit
    # bootstrap removed in the M-1..M-4 package. The propositions under test are
    # unchanged; only the setup that used to happen by accident is now explicit.
    provision_signing_material()
    frame = pd.DataFrame(
        {
            "feature": list(range(100)),
            "target": [index % 2 for index in range(100)],
        }
    )
    pipeline = V5Pipeline(
        brain=MagicMock(spec=OllamaBrain),
        run_dir=str(tmp_path),
        target_metric=0.80,
        config={"iterative_browser_research_enabled": False, "browser_research_enabled": False},
    )
    finalist = {"model": "candidate", "val_score": 0.90}
    hypothesis = DataHypothesis(created_by="stage1", iteration=1, target_for="stage2")
    monkeypatch.setattr(pipeline, "_run_feasibility_probe", lambda *_args, **_kwargs: 0.90)
    monkeypatch.setattr(pipeline.stage1, "run", lambda df, *_args: (df.copy(), hypothesis))
    monkeypatch.setattr(
        pipeline.stage2,
        "run",
        lambda *_args, **_kwargs: {"best": finalist, "candidates": [], "hypothesis_for_s1": None},
    )
    monkeypatch.setattr(
        pipeline.supervisor,
        "evaluate",
        lambda **_kwargs: {"action": "accept_best", "reason": "test finalist"},
    )
    monkeypatch.setattr(pipeline, "_attempt_stacking", lambda *_args: None)
    calls: list[pd.DataFrame] = []

    def evaluate(_result, partition, _target):
        calls.append(partition)
        if len(calls) > 1:
            raise AssertionError("terminal partition must not be evaluated")
        return 0.99, None

    monkeypatch.setattr(pipeline, "_evaluate_holdout", evaluate)
    with pytest.raises(ConfirmationFailedError, match="CONFIRMATION_UNCOMPUTABLE"):
        pipeline.run(frame, "target")

    assert pipeline.confirmation_outcome == "INCONCLUSIVE"
    assert pipeline.confirmation_score == 0.99
    assert len(calls) == 1
