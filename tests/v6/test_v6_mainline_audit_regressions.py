"""Offline boundary regressions; all learner dispatch is replaced with evidence."""

import numpy as np
import pytest
from dataclasses import replace

from backend.automl.v6.contracts import MetricDirection, MetricSpec, TaskSpec, TaskType
from pathlib import Path
from backend.automl.v6.preprocessing_programs import OperatorInvocation, PreprocessingProgram
from backend.automl.v6.v6_mainline import (
    LeakageDetectedError, UnsupportedMetricError, V6MainlineError, V6MainlineOrchestrator,
    score_predictions_deterministic, validate_metric_mapping,
)
from backend.automl.v6.v6_mainline_contracts import V6MainlineCandidateEvidence, V6MainlineState
from backend.automl.v6.v6_mainline_selection import select_finalist_candidate
from tests.v6.test_v6_mainline_core import (
    _build_test_authorization, _build_test_role_assignment, _build_test_split, _digest,
)


@pytest.fixture
def scripted_run(tmp_path, monkeypatch):
    calls = []
    failed_coordinates = set()
    orchestrator = V6MainlineOrchestrator()

    def execute(**kw):
        calls.append(kw)
        valid = kw['coordinate_name'] not in failed_coordinates
        return V6MainlineCandidateEvidence(
            candidate_id=kw['coordinate_name'], learner_id=kw['learner_id'],
            learner_config_digest=_digest('config'), representation_id=kw['representation_id'],
            representation_kind=kw['representation_kind'], feature_program_digest=kw['feature_program_digest'],
            split_digest=kw['split_manifest'].digest, execution_identity=kw['coordinate_name'],
            prediction_evidence_digest=_digest('pred') if valid else None,
            metric_evidence_digest=_digest('metric') if valid else None,
            metric_id='roc_auc', metric_direction=MetricDirection.FAVOR_HIGHER,
            metric_value=0.8 if valid else None, cpu_seconds=None, wall_seconds=None,
            peak_rss_bytes=None, is_valid=valid, tier_tags=kw['tier_tags'],
            failure_reason=None if valid else 'SCRIPTED_REFIT_FAILURE',
        )

    monkeypatch.setattr(orchestrator, '_execute_candidate_fit', execute)
    kwargs = dict(
        run_id='audit_run', task_spec=TaskSpec(
            task_id='audit_task', task_type=TaskType.BINARY, target_column='target',
            metric=MetricSpec(metric_id='roc_auc', direction=MetricDirection.FAVOR_HIGHER,
                              objective_id='max_auc', reporting_name='ROC-AUC'),
            class_labels=('0', '1'),
        ),
        split_manifest=_build_test_split(), role_assignment=_build_test_role_assignment(),
        authorization=_build_test_authorization(), source_identity=_digest('source'),
        features={'x': [float(i + 1) for i in range(40)], 'z': [float(i % 7) for i in range(40)]},
        targets=[i % 2 for i in range(40)], row_ids=[f'row_{i:03d}' for i in range(40)],
        work_dir=tmp_path / 'run',
    )
    return orchestrator, kwargs, calls, failed_coordinates


def test_failed_locked_refit_cannot_report_completion(scripted_run):
    orchestrator, kwargs, _, failures = scripted_run
    failures.add('finalist_refit_eval')
    result = orchestrator.run_pipeline(**kwargs)
    assert result.status == 'FAILED'
    assert result.state is V6MainlineState.FAILED
    assert result.outer_metric_evidence is None
    assert any('REFIT' in reason for reason in result.degraded_reasons)


def test_reusing_orchestrator_has_run_local_counts_and_preprocessing(scripted_run):
    orchestrator, kwargs, _, _ = scripted_run
    first = orchestrator.run_pipeline(**kwargs, preprocessing_program=PreprocessingProgram(program_id='identity'))
    first_receipts = Path(first.decision_provenance.diagnostics['receipt_directory'])
    receipt_contents = {p: p.read_bytes() for p in first_receipts.glob('*.json')}
    second = orchestrator.run_pipeline(**{**kwargs, 'run_id': 'second_run'})
    assert first_receipts != Path(second.decision_provenance.diagnostics['receipt_directory'])
    assert receipt_contents
    assert all(p.read_bytes() == content for p, content in receipt_contents.items())
    assert second.logical_fit_count == first.logical_fit_count
    assert orchestrator.search_preprocessing_pipeline is None
    assert orchestrator.locked_preprocessing_pipeline is None
    assert orchestrator.frozen_preprocessing_recipe is None
    assert sum(e['event'] == 'INTAKE_BEGIN' for e in orchestrator.observed_events) == 1


def test_categories_use_training_mapping_for_validation_and_outer_eval(scripted_run):
    orchestrator, kwargs, calls, _ = scripted_run
    kwargs['features']['cat'] = ['b', 'd'] * 10 + ['d', 'z'] * 5 + ['d', 'a'] * 5
    orchestrator.run_pipeline(**kwargs)
    raw = calls[0]
    cat_index = list(raw['feature_names']).index('cat')
    assert raw['train_X'][1, cat_index] == raw['eval_X'][0, cat_index]
    assert raw['eval_X'][1, cat_index] == 0.0  # unseen category
    refit = calls[-1]
    assert refit['train_X'][1, cat_index] == refit['eval_X'][0, cat_index]
    assert refit['eval_X'][1, cat_index] == 0.0


def test_leakage_detection_does_not_depend_on_outer_eval_labels(scripted_run):
    orchestrator, kwargs, _, _ = scripted_run
    # A copy of the development target remains a leak even when holdout differs.
    kwargs['features']['copy'] = kwargs['targets'][:30] + [99] * 10
    with pytest.raises(LeakageDetectedError, match='EXACT_TARGET_COPY'):
        orchestrator.run_pipeline(**kwargs)


def test_profile_excludes_outer_eval_targets(scripted_run):
    orchestrator, kwargs, _, _ = scripted_run
    result = orchestrator.run_pipeline(**kwargs)
    assert result.decision_provenance.diagnostics['target_distribution'] == {'0': 15, '1': 15}
    assert result.decision_provenance.diagnostics['profile_row_count'] == 30


def test_no_fit_finalist_search_uses_inner_rows_and_locked_refit_uses_outer_rows(scripted_run):
    orchestrator, kwargs, calls, _ = scripted_run
    split = kwargs['split_manifest']
    outer_eval_set = set(split.outer_evaluation_row_ids)
    # Only the scripted evidence seam is invoked; no learner or protected worker fits.
    result = orchestrator.run_pipeline(**kwargs)
    assert result.finalist is not None
    assert len(calls) > 1
    for call in calls[:-1]:
        assert tuple(call['train_row_ids']) == split.inner_fit_row_ids
        assert tuple(call['eval_row_ids']) == split.inner_search_validation_row_ids
        assert not outer_eval_set.intersection(call['train_row_ids'])
        assert not outer_eval_set.intersection(call['eval_row_ids'])
    assert calls[-1]['coordinate_name'] == 'finalist_refit_eval'
    assert tuple(calls[-1]['train_row_ids']) == split.outer_train_row_ids
    assert tuple(calls[-1]['eval_row_ids']) == split.outer_evaluation_row_ids


def test_worker_schema_tracks_expanded_preprocessing_columns(scripted_run):
    orchestrator, kwargs, calls, _ = scripted_run
    kwargs['features']['cat'] = ['a', 'b', 'c', 'd'] * 10
    program = PreprocessingProgram(
        program_id='expanded', categorical_branch=(OperatorInvocation(
            operator_id='CATEGORICAL_ONE_HOT', parameter_profile_id='dense_all',
        ),),
    )
    orchestrator.run_pipeline(**kwargs, preprocessing_program=program)
    for call in calls:
        assert len(call['feature_names']) == call['train_X'].shape[1]
        assert len(call['feature_names']) == call['eval_X'].shape[1]


def test_multiclass_metric_respects_probability_column_order():
    metric = MetricSpec(metric_id='log_loss', direction=MetricDirection.FAVOR_LOWER,
                        objective_id='min_loss', reporting_name='Log Loss')
    score = score_predictions_deterministic(
        metric, TaskType.MULTICLASS, ['z', 'a', 'm'],
        [[0.98, 0.01, 0.01], [0.01, 0.98, 0.01], [0.01, 0.01, 0.98]], ['z', 'a', 'm'],
    )
    assert score == pytest.approx(-np.log(0.98))


def test_regression_rejects_extra_prediction_columns():
    metric = MetricSpec(metric_id='rmse', direction=MetricDirection.FAVOR_LOWER,
                        objective_id='min_rmse', reporting_name='RMSE')
    with pytest.raises(ValueError, match='shape'):
        score_predictions_deterministic(metric, TaskType.REGRESSION, [1.0, 2.0], [[1.0, 99], [2.0, 99]], [])


def test_mae_scoring_and_direction_refuse_rmse_or_invalid_evidence():
    mae = MetricSpec(metric_id='mae', direction=MetricDirection.FAVOR_LOWER,
                     objective_id='min_mae', reporting_name='MAE')
    rmse = MetricSpec(metric_id='rmse', direction=MetricDirection.FAVOR_LOWER,
                      objective_id='min_rmse', reporting_name='RMSE')
    truth, predictions = [0.0, 0.0, 9.0], [[0.0], [0.0], [0.0]]
    assert score_predictions_deterministic(mae, TaskType.REGRESSION, truth, predictions, ()) == pytest.approx(3.0)
    assert score_predictions_deterministic(rmse, TaskType.REGRESSION, truth, predictions, ()) == pytest.approx(np.sqrt(27))
    with pytest.raises(UnsupportedMetricError, match='direction mismatch'):
        validate_metric_mapping(TaskType.REGRESSION, 'mae', MetricDirection.FAVOR_HIGHER)
    with pytest.raises(ValueError, match='row count'):
        score_predictions_deterministic(mae, TaskType.REGRESSION, truth, predictions[:-1], ())
    with pytest.raises(ValueError, match='finite'):
        score_predictions_deterministic(mae, TaskType.REGRESSION, truth, [[0.0], [float('nan')], [0.0]], ())
    from backend.automl.v6.preprocessing_search import PreprocessingSearchEngine, compute_metric_score
    assert compute_metric_score(TaskType.REGRESSION, 'mae', truth, [0.0, 0.0, 0.0]) == pytest.approx(3.0)
    with pytest.raises(ValueError, match='[Dd]irection mismatch'):
        PreprocessingSearchEngine().search(
            None, {}, (), (), task_type=TaskType.REGRESSION, metric_name='mae',
            metric_direction=MetricDirection.FAVOR_HIGHER,
        )


def test_no_fit_core_mae_ranking_and_outer_metric(scripted_run, monkeypatch):
    orchestrator, kwargs, calls, _ = scripted_run
    kwargs['task_spec'] = TaskSpec(
        task_id='regression_task', task_type=TaskType.REGRESSION, target_column='target',
        metric=MetricSpec(metric_id='mae', direction=MetricDirection.FAVOR_LOWER,
                          objective_id='min_mae', reporting_name='MAE'),
    )
    kwargs['targets'] = [float(i % 11) for i in range(40)]
    scripted_execute = orchestrator._execute_candidate_fit
    scores = {'ridge_regression': 0.4, 'hist_gradient_boosting': 0.8,
              'extra_trees': 1.2, 'catboost': 1.6}

    def execute(**call):
        base = scripted_execute(**call)
        return replace(base, metric_id='mae', metric_direction=MetricDirection.FAVOR_LOWER,
                       metric_value=scores[call['learner_id']])

    monkeypatch.setattr(orchestrator, '_execute_candidate_fit', execute)
    result = orchestrator.run_pipeline(**kwargs)
    assert result.finalist.learner_id == 'ridge_regression'
    assert result.finalist.metric_policy.metric_id == 'mae'
    assert result.outer_metric_evidence.metric_id == 'mae'
    assert result.outer_metric_evidence.metric_value == pytest.approx(0.4)
    assert result.decision_provenance.metric_id == 'mae'
    assert calls

    raw = result.decision_provenance.raw_candidates
    with pytest.raises(ValueError, match='metric or direction'):
        select_finalist_candidate((raw[0], replace(raw[1], metric_id='rmse')),
                                 expected_metric=kwargs['task_spec'].metric)
    with pytest.raises(ValueError, match='finite'):
        replace(raw[0], metric_value=float('nan'))


def test_concurrent_or_reentrant_run_is_rejected_before_state_reset(scripted_run, monkeypatch):
    orchestrator, kwargs, _, _ = scripted_run
    execute = orchestrator._execute_candidate_fit

    def reenter(**call):
        with pytest.raises(V6MainlineError, match='already running'):
            orchestrator.run_pipeline(**kwargs)
        return execute(**call)

    monkeypatch.setattr(orchestrator, '_execute_candidate_fit', reenter)
    result = orchestrator.run_pipeline(**kwargs)
    assert result.logical_fit_count > 0


def test_authority_finalization_error_cannot_be_swallowed(scripted_run, monkeypatch):
    orchestrator, kwargs, _, _ = scripted_run
    from backend.automl.v6.gate6_worker import ScriptedSubprocessCoordinator

    def fail_close(*args, **kw):
        raise RuntimeError('authority finalization failed')

    monkeypatch.setattr(ScriptedSubprocessCoordinator, 'close_batch_if_ready', fail_close)
    with pytest.raises(V6MainlineError, match='finalization'):
        orchestrator.run_pipeline(**kwargs)
    assert orchestrator.current_state is V6MainlineState.FAILED


def test_unexpected_run_failure_sets_failed_state(scripted_run):
    orchestrator, kwargs, _, _ = scripted_run
    kwargs['features']['x'] = kwargs['features']['x'][:-1]
    with pytest.raises(V6MainlineError, match='row-aligned'):
        orchestrator.run_pipeline(**kwargs)
    assert orchestrator.current_state is V6MainlineState.FAILED


def test_preprocessing_search_receives_task_class_order(scripted_run, monkeypatch):
    from types import SimpleNamespace
    from backend.automl.v6.preprocessing_search import PreprocessingSearchEngine
    orchestrator, kwargs, _, _ = scripted_run
    received = []

    def search(self, *args, **kw):
        received.append(kw)
        return SimpleNamespace(survivors=())

    monkeypatch.setattr(PreprocessingSearchEngine, 'search', search)
    orchestrator.run_pipeline(**kwargs, enable_deterministic_preprocessing_search=True)
    assert received[0]['class_order'] == kwargs['task_spec'].class_labels
