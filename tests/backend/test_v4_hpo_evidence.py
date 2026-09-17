from __future__ import annotations

import pandas as pd
from sklearn.linear_model import LogisticRegression
import asyncio
import numpy as np

from backend.brain.evidence_ledger import audit_v4_evidence_ledger
from backend.brain.hpo_evidence import make_hpo_evidence
from backend.brain.v4 import hpo_search as hpo_search_module
from backend.brain.v4.experiment import Experiment, ExperimentQueue, ExperimentResult, ExperimentStatus, V4RunState
from backend.brain.v4.experiment_templates import get_template
from backend.brain.v4.hpo_search import run_hpo
from backend.brain.v4.v4_pipeline import V4Pipeline


def _tiny_binary_frame() -> tuple[pd.DataFrame, pd.Series]:
    X = pd.DataFrame(
        {
            "speed": [4.1, 4.3, 4.8, 5.1, 5.0, 4.4, 4.2, 5.4, 5.2, 4.6, 5.5, 4.0],
            "strength": [22, 24, 28, 35, 32, 25, 23, 38, 36, 27, 39, 21],
        }
    )
    y = pd.Series([0, 0, 1, 1, 1, 0, 0, 1, 1, 0, 1, 0], name="drafted")
    return X, y


def test_run_hpo_returns_fitted_estimator_and_evidence_with_randomized_fallback() -> None:
    X, y = _tiny_binary_frame()
    estimator = LogisticRegression(max_iter=1000)

    model, params, score, evidence = run_hpo(
        estimator,
        X,
        y,
        model_name="LogisticRegression",
        param_space={"C": [0.1, 1.0], "solver": ["lbfgs"], "penalty": ["l2"]},
        n_iter=2,
        cv_folds=2,
        timeout_seconds=10,
        return_evidence=True,
    )

    assert hasattr(model, "predict")
    assert params
    assert score >= 0.0
    assert evidence["status"] == "completed"
    assert evidence["search_backend"] == "randomized_search"
    assert evidence["fallback_used"] is True
    assert evidence["completed_trials"] == 2


def test_run_hpo_records_skip_when_no_valid_space() -> None:
    X, y = _tiny_binary_frame()
    estimator = LogisticRegression(max_iter=1000)

    model, params, score, evidence = run_hpo(
        estimator,
        X,
        y,
        model_name="LogisticRegression",
        param_space={"not_a_logreg_param": [1, 2]},
        n_iter=3,
        cv_folds=2,
        return_evidence=True,
    )

    assert hasattr(model, "classes_")
    assert params == {}
    assert score == 0.0
    assert evidence["status"] == "skipped"
    assert evidence["stop_reason"] == "no_valid_hpo_params"


def test_randomized_hpo_fallback_stays_single_process(monkeypatch) -> None:
    X, y = _tiny_binary_frame()
    captured: dict[str, object] = {}

    class FakeRandomizedSearchCV:
        def __init__(self, estimator, param_distributions, **kwargs) -> None:
            captured["n_jobs"] = kwargs.get("n_jobs")
            self.estimator = estimator
            self.best_params_ = {}
            self.best_score_ = 0.5

        def fit(self, X_train, y_train):
            self.best_estimator_ = self.estimator.fit(X_train, y_train)
            return self

    monkeypatch.setattr(hpo_search_module, "RandomizedSearchCV", FakeRandomizedSearchCV)
    hpo_search_module._run_randomized_hpo(
        LogisticRegression(max_iter=1000),
        X,
        y,
        model_name="ExtraTrees",
        param_space={"C": [1.0]},
        n_iter=1,
        cv_folds=2,
        scoring="accuracy",
        random_state=42,
        timeout_seconds=10,
    )

    assert captured["n_jobs"] == 1


def test_v4_experiment_calls_hpo_and_preserves_evidence(monkeypatch) -> None:
    X, y = _tiny_binary_frame()
    pipeline = V4Pipeline(max_rounds=1)
    experiment = Experiment(
        name="audited_hpo_logreg",
        model_name="LogisticRegression",
        reason="prove HPO evidence is carried through the experiment result",
        hpo_trials=3,
        hpo_timeout_seconds=30,
    )
    template = pipeline._resolve_template_for_experiment(experiment, "classification")
    state = V4RunState(
        run_id="test_hpo",
        target_col="drafted",
        target_score=0.9,
        task_type="classification",
        profile={"rows_after_intake": len(X)},
    )

    calls: list[dict[str, object]] = []

    def fake_run_hpo(model, X_train, y_train, **kwargs):
        calls.append(kwargs)
        callback = kwargs.get("trial_callback")
        if callback:
            callback({"trial_number": 0, "score": 0.66, "params": {"C": 0.5}})
        model.set_params(C=0.5)
        model.fit(X_train, y_train)
        evidence = make_hpo_evidence(
            status="completed",
            model_name=kwargs["model_name"],
            requested_trials=kwargs["n_iter"],
            completed_trials=1,
            best_cv_score=0.66,
            best_params={"C": 0.5},
            search_backend="test_search",
            timeout_seconds=kwargs["timeout_seconds"],
            stop_reason="completed",
        )
        return model, {"C": 0.5}, 0.66, evidence

    monkeypatch.setattr("backend.brain.v4.v4_pipeline.run_hpo", fake_run_hpo)

    result = pipeline._run_experiment_with_template(
        experiment=experiment,
        template=template,
        X_train=X,
        y_train=y,
        X_val=X,
        y_val=y,
        task_type="classification",
        dispatcher=None,
        state=state,
    )

    assert calls
    assert calls[0]["return_evidence"] is True
    assert result.hpo_evidence["status"] == "completed"
    assert result.hpo_evidence["best_params"] == {"C": 0.5}
    assert state.hpo_history[-1]["search_backend"] == "test_search"
    assert "hpo_started" in {event["event"] for event in state.trace_events}
    assert "hpo_trial_completed" in {event["event"] for event in state.trace_events}
    assert "hpo_completed" in {event["event"] for event in state.trace_events}


def test_v4_hpo_budget_caps_heavy_models_after_strong_anchor() -> None:
    pipeline = V4Pipeline(max_rounds=1)
    experiment = Experiment(
        name="bounded_rf",
        model_name="RandomForest",
        reason="heavy family should be bounded when anchor is already strong",
        hpo_trials=25,
        hpo_timeout_seconds=180,
    )
    state = V4RunState(
        run_id="budget",
        target_col="drafted",
        target_score=0.9,
        best_score=0.795,
        profile={"rows_after_intake": 3500},
    )

    trials, timeout, reason = pipeline._resolve_hpo_budget(
        state=state,
        experiment=experiment,
        requested_trials=experiment.hpo_trials,
        task_type="classification",
    )

    assert trials == 6
    assert timeout == 75
    assert reason == "strong_anchor_tree_ensemble_cap"


def test_v4_hpo_budget_caps_catboost_after_strong_anchor() -> None:
    pipeline = V4Pipeline(max_rounds=1)
    experiment = Experiment(
        name="bounded_catboost",
        model_name="CatBoost",
        reason="optional heavy boosting should be bounded once the anchor is already strong",
        hpo_trials=20,
        hpo_timeout_seconds=180,
    )
    state = V4RunState(
        run_id="budget_catboost",
        target_col="drafted",
        target_score=0.9,
        best_score=0.795,
        profile={"rows_after_intake": 3500},
    )

    trials, timeout, reason = pipeline._resolve_hpo_budget(
        state=state,
        experiment=experiment,
        requested_trials=experiment.hpo_trials,
        task_type="classification",
    )

    assert trials == 2
    assert timeout == 45
    assert reason == "strong_anchor_catboost_cap"


def test_v4_hpo_budget_caps_neural_after_strong_anchor() -> None:
    pipeline = V4Pipeline(max_rounds=1)
    experiment = Experiment(
        name="bounded_nn",
        model_name="VixanaTabularNNClassifier",
        reason="neural retry should get a short audition after a strong anchor",
        hpo_trials=15,
        hpo_timeout_seconds=180,
    )
    state = V4RunState(
        run_id="budget_neural",
        target_col="drafted",
        target_score=0.9,
        best_score=0.795,
        profile={"rows_after_intake": 3500},
    )

    trials, timeout, reason = pipeline._resolve_hpo_budget(
        state=state,
        experiment=experiment,
        requested_trials=experiment.hpo_trials,
        task_type="classification",
    )

    assert trials == 3
    assert timeout == 45
    assert reason == "strong_anchor_neural_cap"


def test_v4_hpo_budget_caps_slow_gradient_boosting_after_strong_anchor() -> None:
    pipeline = V4Pipeline(max_rounds=1)
    experiment = Experiment(
        name="bounded_gb",
        model_name="GradientBoosting",
        reason="classic sklearn gradient boosting should not own the run after a strong anchor",
        hpo_trials=12,
        hpo_timeout_seconds=120,
    )
    state = V4RunState(
        run_id="budget_gb",
        target_col="drafted",
        target_score=0.9,
        best_score=0.798,
        profile={"rows_after_intake": 3500},
    )

    trials, timeout, reason = pipeline._resolve_hpo_budget(
        state=state,
        experiment=experiment,
        requested_trials=experiment.hpo_trials,
        task_type="classification",
    )

    assert trials == 2
    assert timeout == 35
    assert reason == "strong_anchor_slow_boosting_cap"
    assert pipeline._resolve_hpo_cv_folds(state, experiment) == 2


def test_v4_protected_domain_hpo_retries_keep_their_floor() -> None:
    pipeline = V4Pipeline(max_rounds=1)
    state = V4RunState(
        run_id="protected_hpo_floor",
        target_col="drafted",
        target_score=0.9,
        task_type="classification",
        task_subtype="binary_classification",
        best_score=0.801,
        profile={"rows_after_intake": 2781, "sports_combine_signals": True},
    )
    experiment = Experiment(
        name="protected_domain_tree_boosted_retry",
        model_name="HistGradientBoosting",
        reason="protected retry floor",
        preprocessing_branch="position_relative_athletic_linear_safe",
        hpo_trials=12,
        hpo_timeout_seconds=90,
        retry_kind="protected_domain:domain_tree_boosted_retry",
    )

    trials, timeout, reason = pipeline._resolve_hpo_budget(
        state=state,
        experiment=experiment,
        requested_trials=experiment.hpo_trials,
        task_type="classification",
    )

    assert trials == 12
    assert timeout == 90
    assert reason == "protected_domain_hpo_floor"


def test_v4_stops_heavy_tail_after_cv_backed_plateau() -> None:
    pipeline = V4Pipeline(max_rounds=15)
    state = V4RunState(
        run_id="plateau",
        target_col="Drafted",
        target_score=0.935,
        best_score=0.7989,
        best_selection_score=0.797,
        raw_best_score=0.8007,
        current_round=12,
        profile={"rows_after_intake": 2781},
        hpo_history=[{"best_cv_score": 0.8084, "status": "completed"}],
    )
    state.experiment_queue.add(
        Experiment(
            name="late_mlp",
            model_name="VixanaTabularNNClassifier",
            reason="late heavy candidate",
            template_id="stage2_neural_tabular_hpo",
        )
    )

    assert pipeline._should_stop_for_evidence_plateau(state) is True
    assert state.agent_messages[-1].startswith("[Budget] Stopped the heavy tail")
    assert state.trace_events[-1]["event"] == "evidence_plateau_stop"


def test_v4_stops_heavy_tail_a_bit_earlier_when_plateau_is_clear() -> None:
    pipeline = V4Pipeline(max_rounds=15)
    state = V4RunState(
        run_id="plateau_early",
        target_col="Drafted",
        target_score=0.935,
        best_score=0.7935,
        best_selection_score=0.792,
        raw_best_score=0.7953,
        current_round=10,
        rounds_without_improvement=2,
        profile={"rows_after_intake": 2781},
        hpo_history=[{"best_cv_score": 0.7990, "status": "completed"}],
    )
    state.experiment_queue.add(
        Experiment(
            name="late_catboost",
            model_name="CatBoost",
            reason="late heavy candidate",
            template_id="regularized_catboost",
        )
    )

    assert pipeline._should_stop_for_evidence_plateau(state) is True
    assert state.trace_events[-1]["pending_heavy_templates"] == ["regularized_catboost"]


def test_v4_queue_experiment_if_new_blocks_repeated_runtime_signature() -> None:
    pipeline = V4Pipeline(max_rounds=4)
    state = V4RunState(run_id="dedupe", target_col="Drafted", target_score=0.9)
    experiment = Experiment(
        name="deep_feature_synthesis",
        model_name="LogisticRegression",
        reason="same escalation idea",
        feature_strategy="dfs",
        feature_instructions={"dfs_depth": 2, "max_features": 200},
        preprocessing="linear_safe",
        preprocessing_branch="linear_safe",
        balancing="class_weight",
    )
    state.seen_experiment_signatures.append(experiment.signature())

    queued = pipeline._queue_experiment_if_new(
        state=state,
        experiment=experiment,
        agent_label="Escalation",
    )

    assert queued is False
    assert state.experiment_queue.pending_count == 0
    assert "Skipped duplicate experiment deep_feature_synthesis" in state.agent_messages[-1]


def test_v4_selection_uses_cv_evidence_for_stable_hpo_candidate() -> None:
    pipeline = V4Pipeline(max_rounds=1)
    state = V4RunState(run_id="selection", target_col="Drafted", target_score=0.935)
    logistic = ExperimentResult(
        experiment_id="logreg",
        experiment_name="deep_feature_synthesis",
        model_name="LogisticRegression",
        score=0.7953321364,
        overfitting_gap=0.0226,
    )
    logistic.selection_score = pipeline._selection_score(logistic)
    hgb = ExperimentResult(
        experiment_id="hgb_count",
        experiment_name="stage2_histgbm_count_safe_hpo_deterministic",
        model_name="HistGradientBoosting",
        score=0.7989228007,
        overfitting_gap=0.0653,
        hpo_evidence={"best_cv_score": 0.8084519475, "status": "completed"},
    )
    hgb.selection_score = pipeline._selection_score(hgb)

    assert hgb.selection_score > logistic.selection_score
    assert state.update_best(logistic) is True
    assert state.update_best(hgb) is True
    assert state.best_model_name == "HistGradientBoosting"
    assert state.raw_best_model_name == "HistGradientBoosting"


def test_v4_tracks_raw_best_without_promoting_cv_weak_candidate() -> None:
    pipeline = V4Pipeline(max_rounds=1)
    state = V4RunState(run_id="raw_best", target_col="Drafted", target_score=0.935)
    trusted = ExperimentResult(
        experiment_id="trusted",
        experiment_name="deep_feature_synthesis",
        model_name="LogisticRegression",
        score=0.7953321364,
        overfitting_gap=0.0226,
    )
    trusted.selection_score = pipeline._selection_score(trusted)
    raw_candidate = ExperimentResult(
        experiment_id="catboost",
        experiment_name="regularized_catboost",
        model_name="CatBoost",
        score=0.8007181329,
        overfitting_gap=0.095,
        hpo_evidence={"best_cv_score": 0.786413, "status": "completed"},
    )
    raw_candidate.selection_score = pipeline._selection_score(raw_candidate)

    assert raw_candidate.score > trusted.score
    assert raw_candidate.selection_score < trusted.selection_score
    assert state.update_best(trusted) is True
    assert state.update_best(raw_candidate) is False
    assert state.best_model_name == "LogisticRegression"
    assert state.raw_best_model_name == "CatBoost"
    assert state.raw_best_score == raw_candidate.score


def test_v4_update_best_materializes_selection_score_for_baselines() -> None:
    state = V4RunState(run_id="baseline_selection", target_col="Drafted", target_score=0.9)
    baseline = ExperimentResult(
        experiment_id="baseline",
        experiment_name="quick_baseline",
        model_name="LogisticRegression",
        score=0.7899,
        selection_score=0.0,
    )
    later = ExperimentResult(
        experiment_id="later",
        experiment_name="later_safe",
        model_name="LogisticRegression",
        score=0.7882,
        selection_score=0.7882,
    )

    assert state.update_best(baseline) is True
    assert baseline.selection_score == baseline.score
    assert state.update_best(later) is False
    assert state.best_score == baseline.score


def test_v4_records_hpo_skip_when_trials_not_requested() -> None:
    X, y = _tiny_binary_frame()
    pipeline = V4Pipeline(max_rounds=1)
    experiment = Experiment(
        name="skip_hpo_logreg",
        model_name="LogisticRegression",
        reason="skip path should still be auditable",
        hpo_trials=1,
    )
    template = pipeline._resolve_template_for_experiment(experiment, "classification")
    state = V4RunState(
        run_id="skip",
        target_col="drafted",
        target_score=0.9,
        task_type="classification",
        profile={"rows_after_intake": len(X)},
    )

    result = pipeline._run_experiment_with_template(
        experiment=experiment,
        template=template,
        X_train=X,
        y_train=y,
        X_val=X,
        y_val=y,
        task_type="classification",
        dispatcher=None,
        state=state,
    )

    assert result.hpo_evidence["status"] == "skipped"
    assert result.hpo_evidence["stop_reason"] == "hpo_trials_not_requested"
    assert state.hpo_history[-1]["status"] == "skipped"
    assert "hpo_skipped" in {event["event"] for event in state.trace_events}


def test_v4_catboost_class_weight_uses_supported_balancing(monkeypatch) -> None:
    X, y = _tiny_binary_frame()
    pipeline = V4Pipeline(max_rounds=1)
    experiment = Experiment(
        name="catboost_balance",
        model_name="CatBoost",
        reason="CatBoost should not receive sklearn class_weight=balanced",
        balancing="class_weight",
        hpo_trials=1,
        template_id="stage2_catboost_count_safe_hpo",
    )
    template = get_template("stage2_catboost_count_safe_hpo")
    assert template is not None

    created_models: list[FakeCatBoost] = []

    class FakeCatBoost:
        def __init__(self) -> None:
            self.params: dict[str, object] = {}
            self.classes_ = np.array([0, 1])

        def set_params(self, **kwargs):
            self.params.update(kwargs)
            return self

        def fit(self, X_train, y_train):
            self.classes_ = np.unique(np.asarray(y_train))
            return self

        def predict(self, X_eval):
            return np.zeros(len(X_eval), dtype=int)

        def get_params(self, deep: bool = True):
            return dict(self.params)

    def fake_build_estimator(model_name, task_type, params):
        assert model_name == "CatBoost"
        model = FakeCatBoost()
        model.set_params(**params)
        created_models.append(model)
        return model

    monkeypatch.setattr("backend.brain.v4.v4_pipeline._is_model_available", lambda model_name, task_type: True)
    monkeypatch.setattr("backend.brain.v4.v4_pipeline.build_estimator", fake_build_estimator)

    result = pipeline._run_experiment_with_template(
        experiment=experiment,
        template=template,
        X_train=X,
        y_train=y,
        X_val=X,
        y_val=y,
        task_type="classification",
        dispatcher=None,
        state=None,
    )

    assert result.status == ExperimentStatus.COMPLETED
    assert created_models
    params = created_models[0].get_params()
    assert params.get("auto_class_weights") == "Balanced"
    assert params.get("class_weight") != "balanced"


def test_experiment_queue_dedupes_runtime_equivalent_candidates() -> None:
    queue = ExperimentQueue()
    failed = Experiment(
        name="regularized_catboost",
        model_name="CatBoost",
        reason="first attempt",
        preprocessing_branch="count_safe_tree",
        preprocessing="count_safe_tree",
        balancing="class_weight",
        template_id="stage0_rf_count_safe",
    )
    queue.add(failed)
    failed.status = ExperimentStatus.FAILED

    duplicate = Experiment(
        name="regularized_catboost_retry",
        model_name="CatBoost",
        reason="same runtime signature should be skipped",
        preprocessing_branch="count_safe_tree",
        preprocessing="count_safe_tree",
        balancing="class_weight",
        template_id="stage0_rf_count_safe",
    )
    distinct_retry = Experiment(
        name="judge_retry_variant",
        model_name="CatBoost",
        reason="retry with different bounded space should still be allowed",
        preprocessing_branch="count_safe_tree",
        preprocessing="count_safe_tree",
        balancing="class_weight",
        template_id="stage0_rf_count_safe",
        retry_kind="judge_overfit_retry",
        hpo_space={"depth": {"low": 4, "high": 6}},
    )

    queue.add(duplicate)
    queue.add(distinct_retry)

    assert len(queue.experiments) == 2
    assert queue.experiments[0].name == "regularized_catboost"
    assert queue.experiments[1].name == "judge_retry_variant"


def test_backend_status_exposes_hpo_contract(monkeypatch) -> None:
    from backend import main as main_module

    monkeypatch.setattr(main_module, "session_containers_active", lambda: False)
    run_id = "run_hpo_status_contract"
    main_module.RUNS[run_id] = main_module.init_run_state(run_id)
    main_module.ensure_run_runtime(run_id)
    hpo_status = make_hpo_evidence(
        status="running",
        model_name="HistGradientBoosting",
        requested_trials=8,
        completed_trials=3,
        best_cv_score=0.791,
        search_backend="optuna",
        timeout_seconds=90,
        stop_reason="strong_anchor_medium_data_heavy_family_cap",
    )
    active_trial = {"trial_number": 3, "score": 0.791}
    main_module.sync_run_fields(
        run_id,
        stage="stage_2_modeling",
        hpo_status=hpo_status,
        hpo_history=[hpo_status],
        hpo_active_trial=active_trial,
        hpo_best_cv_score=0.791,
        hpo_stop_reason="strong_anchor_medium_data_heavy_family_cap",
    )

    payload = asyncio.run(main_module.get_status(run_id))

    assert payload["hpo_status"]["status"] == "running"
    assert payload["hpo_history"][0]["completed_trials"] == 3
    assert payload["hpo_active_trial"] == active_trial
    assert payload["hpo_best_cv_score"] == 0.791
    assert payload["hpo_stop_reason"] == "strong_anchor_medium_data_heavy_family_cap"


def test_v4_evidence_ledger_fails_when_hpo_trace_is_missing() -> None:
    hpo_item = make_hpo_evidence(status="completed", model_name="LogisticRegression", requested_trials=3)
    ledger = audit_v4_evidence_ledger(
        [
            {"event": "data_intake_complete"},
            {"event": "baselines_complete"},
            {"event": "strategy_complete"},
            {"event": "final_keeper_promotion"},
        ],
        data_intake={"repair_applied": False},
        hpo_history=[hpo_item],
        final_summary={"best_model": "LogisticRegression", "best_score": 0.8},
    )

    assert ledger["status"] == "failed"
    assert "hpo_execution" in ledger["missing_actions"]


def test_v4_evidence_ledger_passes_with_required_trace_proof() -> None:
    hpo_item = make_hpo_evidence(status="completed", model_name="LogisticRegression", requested_trials=3)
    ledger = audit_v4_evidence_ledger(
        [
            {"event": "data_intake_complete", "data_intake": {"repair_applied": True}},
            {"event": "baselines_complete"},
            {"event": "strategy_complete"},
            {"event": "hpo_started"},
            {"event": "hpo_completed"},
            {"event": "final_keeper_promotion"},
        ],
        data_intake={"repair_applied": True},
        hpo_history=[hpo_item],
        final_summary={"best_model": "LogisticRegression", "best_score": 0.8},
    )

    assert ledger["status"] == "passed"
    assert ledger["missing_actions"] == []
    assert ledger["checks"]["target_repair"]["status"] == "passed"
    assert ledger["hpo_event_count"] == 2
