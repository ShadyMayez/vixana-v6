"""Regression checks for independently reproduced preprocessing boundary defects."""
from dataclasses import replace

import numpy as np
import pytest

from backend.automl.v6.contracts import TaskType
from backend.automl.v6.dataset_processing_profile import build_dataset_processing_profile
from backend.automl.v6.preprocessing_executor import (
    NonFiniteTransformedOutputError, PreprocessingExecutor,
)
from backend.automl.v6.preprocessing_programs import (
    OperatorInvocation as Op, PreprocessingProgram, PreprocessingProgramMetadata,
)
from backend.automl.v6.preprocessing_probe_models import PROBE_LINEAR
from backend.automl.v6.preprocessing_search import (
    PreprocessingSearchEngine, SplitCustodyViolationError, generate_development_folds,
)


@pytest.mark.parametrize('operator,profile', [('PCA_VAR_95', 'var_95'), ('TRUNCATED_SVD_128', 'svd_128')])
def test_global_reducer_fits_same_mixed_matrix_as_transform(operator, profile):
    data = {'x': [float(i) for i in range(12)], 'cat': ['a', 'b', 'c'] * 4}
    program = PreprocessingProgram(
        program_id='mixed_reduction',
        numeric_branch=(Op('NUMERIC_STANDARD_SCALE'),),
        categorical_branch=(Op('CATEGORICAL_ONE_HOT', 'sparse_default'),),
        global_transforms=(Op(operator, profile, {'seed': 17}),),
    )
    pipeline = PreprocessingExecutor.fit(program, data)
    view = pipeline.transform(data)
    assert view.row_count == 12
    assert view.feature_count == len(view.feature_names)
    assert np.isfinite(view.dense_matrix).all()
    assert not view.is_sparse
    assert pipeline.seed == 17
    refitted = PreprocessingExecutor.refit_locked_recipe(pipeline.to_frozen_recipe(), data)
    np.testing.assert_allclose(refitted.transform(data).dense_matrix, view.dense_matrix)
    assert not pipeline.to_frozen_recipe().output_representation_contract['is_sparse']
    assert pipeline.transform({'x': [], 'cat': []}).dense_matrix.shape == (0, view.feature_count)


def test_sparse_view_rejects_nonfinite_numeric_values():
    program = PreprocessingProgram(program_id='finite_sparse', categorical_branch=(Op('CATEGORICAL_ONE_HOT', 'sparse_default'),))
    pipeline = PreprocessingExecutor.fit(program, {'x': [1.0, 2.0], 'cat': ['a', 'b']})
    with pytest.raises(NonFiniteTransformedOutputError):
        pipeline.transform({'x': [float('inf')], 'cat': ['b']})


def test_locked_refit_preserves_program_metadata_seed_and_digest():
    data = {'x': [float(i) for i in range(6)], 'y': [0.0, 3.0, 2.0, 1.0, 4.0, 8.0]}
    program = PreprocessingProgram(
        program_id='locked_seed', numeric_branch=(Op('NUMERIC_STANDARD_SCALE'),),
        global_transforms=(Op('PCA_VAR_95', 'var_95'),),
        metadata=PreprocessingProgramMetadata(seed=13, tags=('locked',)),
    )
    pipeline = PreprocessingExecutor.fit(program, data, seed=13)
    refitted = PreprocessingExecutor.refit_locked_recipe(pipeline.to_frozen_recipe(), data)
    assert refitted.program.digest == program.digest
    np.testing.assert_allclose(refitted.transform(data).dense_matrix, pipeline.transform(data).dense_matrix)


def test_search_rejects_leaked_override_before_any_fit(monkeypatch):
    data = {'x': [float(i) for i in range(12)]}
    row_ids = tuple(f'r{i}' for i in range(12))
    targets = [i % 2 for i in range(12)]
    folds = generate_development_folds(row_ids, targets=targets)
    leaked = tuple(replace(fold, fold_train_row_ids=row_ids) for fold in folds)
    def unexpected_fit(*args, **kwargs):
        pytest.fail('Invalid split reached fitting')
    monkeypatch.setattr(PreprocessingExecutor, 'fit', unexpected_fit)
    with pytest.raises(SplitCustodyViolationError):
        PreprocessingSearchEngine(probes=[PROBE_LINEAR]).search(
            build_dataset_processing_profile(data), data, row_ids, targets,
            task_type=TaskType.BINARY, folds_override=leaked,
        )


def test_executor_preserves_unsupported_type_evidence():
    from backend.automl.v6.preprocessing_executor import RuntimeRepresentationIncompatibilityError
    program = PreprocessingProgram(program_id='mixed_objects', categorical_branch=(Op('CATEGORICAL_ORDINAL'),))
    with pytest.raises(RuntimeRepresentationIncompatibilityError, match='UNSUPPORTED'):
        PreprocessingExecutor.fit(program, {'x': [1, {'nested': 2}, 'text']})


def test_no_mean_scaling_profile_does_not_center():
    program = PreprocessingProgram(program_id='no_mean', numeric_branch=(Op('NUMERIC_STANDARD_SCALE', 'no_mean'),))
    pipeline = PreprocessingExecutor.fit(program, {'x': [10.0, 20.0]})
    np.testing.assert_allclose(pipeline.transform({'x': [10.0, 20.0]}).dense_matrix[:, 0], [2.0, 4.0])


def test_empty_sparse_transform_preserves_storage_contract():
    program = PreprocessingProgram(program_id='empty_sparse', categorical_branch=(Op('CATEGORICAL_ONE_HOT', 'sparse_default'),))
    pipeline = PreprocessingExecutor.fit(program, {'cat': ['a', 'b']})
    view = pipeline.transform({'cat': []})
    assert view.is_sparse
    assert view.dense_matrix is None
    assert view.sparse_matrix.shape == (0, 1)


@pytest.mark.parametrize('defect', ['duplicate_development', 'duplicate_val', 'missing_val', 'unknown_train', 'duplicate_fold', 'empty_train'])
def test_fold_custody_validation_rejects_invalid_manifests(defect):
    from backend.automl.v6.preprocessing_search import validate_development_folds
    rows = tuple(f'r{i}' for i in range(12))
    folds = list(generate_development_folds(rows))
    if defect == 'duplicate_development':
        rows = rows + rows[:1]
    elif defect == 'duplicate_val':
        folds[0] = replace(folds[0], fold_val_row_ids=folds[0].fold_val_row_ids * 2)
    elif defect == 'missing_val':
        folds[0] = replace(folds[0], fold_val_row_ids=folds[0].fold_val_row_ids[1:])
    elif defect == 'unknown_train':
        folds[0] = replace(folds[0], fold_train_row_ids=('not_development',))
    elif defect == 'duplicate_fold':
        folds[1] = replace(folds[1], fold_idx=folds[0].fold_idx)
    elif defect == 'empty_train':
        folds[0] = replace(folds[0], fold_train_row_ids=())
    with pytest.raises(SplitCustodyViolationError):
        validate_development_folds(folds, rows)


def test_numeric_column_binding_does_not_transform_other_columns():
    program = PreprocessingProgram(program_id='bound_scaler', numeric_branch=(Op('NUMERIC_STANDARD_SCALE', input_columns=('x',)),))
    data = {'x': [10.0, 20.0], 'y': [100.0, 200.0]}
    view = PreprocessingExecutor.fit(program, data).transform(data)
    np.testing.assert_allclose(view.dense_matrix, [[-1.0, 100.0], [1.0, 200.0]])


def test_structural_column_binding_does_not_drop_other_columns():
    program = PreprocessingProgram(program_id='bound_drop', numeric_branch=(Op('STRUCTURAL_DROP_CONSTANT', input_columns=('x',)),))
    data = {'x': [10.0, 10.0], 'y': [100.0, 100.0]}
    view = PreprocessingExecutor.fit(program, data).transform(data)
    assert view.feature_names == ('y',)
    np.testing.assert_allclose(view.dense_matrix, [[100.0], [100.0]])


def test_categorical_imputer_binding_does_not_rewrite_other_columns():
    program = PreprocessingProgram(
        program_id='bound_cat_imputer', categorical_branch=(
            Op('CATEGORICAL_IMPUTE_MISSING_TOKEN', input_columns=('x',)),
            Op('CATEGORICAL_ORDINAL'),
        ),
    )
    data = {'x': ['a', None], 'y': ['b', None]}
    view = PreprocessingExecutor.fit(program, data).transform(data)
    assert view.dense_matrix[1, 0] >= 0
    assert view.dense_matrix[1, 1] == -1


@pytest.mark.parametrize('targets,order,probabilities', [
    ([1, 2], None, [0.1, 0.9]),
    (['a', 'b'], ['b', 'a'], [0.9, 0.1]),
])
def test_binary_metric_uses_probability_class_order(targets, order, probabilities):
    from backend.automl.v6.preprocessing_search import compute_metric_score
    assert compute_metric_score(TaskType.BINARY, 'log_loss', targets, probabilities, class_order=order) == pytest.approx(-np.log(0.9))
    assert compute_metric_score(TaskType.BINARY, 'roc_auc', targets, probabilities, class_order=order) == 1.0


def test_multiclass_metric_uses_declared_unsorted_columns():
    from backend.automl.v6.preprocessing_search import compute_metric_score
    score = compute_metric_score(TaskType.MULTICLASS, 'log_loss', ['a', 'b', 'c'],
        [[0.1, 0.8, 0.1], [0.1, 0.1, 0.8], [0.8, 0.1, 0.1]], class_order=['c', 'a', 'b'])
    assert score == pytest.approx(-np.log(0.8))


def test_probe_prediction_reorders_columns_and_fills_absent_classes():
    from backend.automl.v6.preprocessing_probe_models import predict_probe_model
    class Probe:
        classes_ = np.array(['a', 'c'])
        def predict_proba(self, values):
            return np.array([[0.2, 0.8], [0.6, 0.4]])
    data = {'x': [0.0, 1.0]}
    view = PreprocessingExecutor.fit(PreprocessingProgram(program_id='identity'), data).transform(data)
    prediction = predict_probe_model(Probe(), PROBE_LINEAR, TaskType.MULTICLASS, view, class_order=['c', 'b', 'a'])
    np.testing.assert_allclose(prediction, [[0.8, 0.0, 0.2], [0.4, 0.0, 0.6]])


def test_search_class_order_changes_columns_not_scores():
    from backend.automl.v6.contracts import MetricDirection
    from backend.automl.v6.preprocessing_planner import PlannerConfig, PreprocessingCandidatePlanner
    data = {'x': [float(i) for i in range(24)]}
    rows = [f'r{i}' for i in range(24)]
    targets = [1 if i < 12 else 2 for i in range(24)]
    engine = PreprocessingSearchEngine(planner=PreprocessingCandidatePlanner(PlannerConfig(max_candidates=1)), probes=[PROBE_LINEAR])
    kwargs = dict(task_type=TaskType.BINARY, metric_name='log_loss', metric_direction=MetricDirection.MINIMIZE)
    forward = engine.search(build_dataset_processing_profile(data), data, rows, targets, class_order=['1', '2'], **kwargs)
    reverse = engine.search(build_dataset_processing_profile(data), data, rows, targets, class_order=['2', '1'], **kwargs)
    assert len(forward.oof_prediction_artifacts) == len(reverse.oof_prediction_artifacts) == 1
    f_art = forward.oof_prediction_artifacts[0]
    r_art = reverse.oof_prediction_artifacts[0]
    assert f_art.aggregate_metric == pytest.approx(r_art.aggregate_metric)
    np.testing.assert_allclose(np.array(f_art.predictions), 1.0 - np.array(r_art.predictions))


def test_probe_fitting_preserves_distinct_numeric_string_labels():
    from backend.automl.v6.preprocessing_probe_models import fit_probe_model
    data = {'x': [float(i) for i in range(6)]}
    view = PreprocessingExecutor.fit(PreprocessingProgram(program_id='class_identity'), data).transform(data)
    model = fit_probe_model(PROBE_LINEAR, TaskType.BINARY, view, ['01', '01', '01', '1', '1', '1'], seed=42)
    assert tuple(model.classes_) == ('01', '1')


@pytest.mark.parametrize('order', [('1', '1'), ('1', '3')])
def test_invalid_search_class_order_stops_before_fitting(monkeypatch, order):
    data = {'x': [float(i) for i in range(6)]}
    def unexpected_fit(*args, **kwargs):
        pytest.fail('Invalid class identities reached fitting')
    monkeypatch.setattr(PreprocessingExecutor, 'fit', unexpected_fit)
    with pytest.raises(ValueError, match='class_order'):
        PreprocessingSearchEngine(probes=[PROBE_LINEAR]).search(
            build_dataset_processing_profile(data), data, [f'r{i}' for i in range(6)], [1, 2] * 3,
            class_order=order,
        )


@pytest.mark.parametrize('branch,operator,profile,parameters', [
    ('numeric_branch', 'NUMERIC_IMPUTE_MEDIAN', 'with_indicator', {}),
    ('numeric_branch', 'NUMERIC_IMPUTE_MEAN', 'default', {'add_indicator': True}),
    ('numeric_branch', 'NUMERIC_ROBUST_SCALE', 'default', {'quantile_range': [10, 90]}),
    ('categorical_branch', 'CATEGORICAL_ONE_HOT', 'dense_all', {'handle_unknown': 'error'}),
    ('categorical_branch', 'CATEGORICAL_ONE_HOT', 'dense_all', {'drop': 'if_binary'}),
    ('global_transforms', 'PCA_VAR_95', 'var_95', {'n_components': 1, 'seed': 42}),
    ('global_transforms', 'TRUNCATED_SVD_128', 'svd_128', {'algorithm': 'arpack', 'seed': 42}),
])
def test_unimplemented_preprocessing_options_rejected_before_fit(branch, operator, profile, parameters):
    from backend.automl.v6.preprocessing_executor import PreprocessingCompilationRejectionError
    branches = {branch: (Op(operator, profile, parameters),)}
    if operator == 'PCA_VAR_95':
        branches['numeric_branch'] = (Op('NUMERIC_STANDARD_SCALE'),)
    program = PreprocessingProgram(program_id='unimplemented', **branches)
    with pytest.raises(PreprocessingCompilationRejectionError):
        PreprocessingExecutor.fit(program, {'x': [1., 2., 3., 4.], 'cat': ['a', 'b', 'a', 'b']})


@pytest.mark.parametrize('operator,profile', [('PCA_VAR_95', 'var_95'), ('TRUNCATED_SVD_128', 'svd_128')])
def test_branch_reducer_cannot_be_silently_ignored(operator, profile):
    from backend.automl.v6.preprocessing_executor import PreprocessingCompilationRejectionError
    program = PreprocessingProgram(program_id='ignored_reducer',
        numeric_branch=(Op('NUMERIC_STANDARD_SCALE'), Op(operator, profile, {'seed': 42})))
    with pytest.raises(PreprocessingCompilationRejectionError):
        PreprocessingExecutor.fit(program, {'x': [1., 2., 3., 4.], 'y': [2., 4., 6., 8.]})


def test_probe_search_reuses_only_candidate_local_fold_pipelines(monkeypatch):
    from collections import Counter
    n = 24
    data = {'x': [float(i) for i in range(n)], 'cat': ['a', 'b', 'c'] * 8}
    rows = [f'r{i}' for i in range(n)]
    targets = [i % 2 for i in range(n)]
    profile = build_dataset_processing_profile(data)
    original = PreprocessingExecutor.fit
    calls = []
    def fit(program, *args, **kwargs):
        calls.append((program.digest, kwargs['fold_identity']))
        return original(program, *args, **kwargs)
    monkeypatch.setattr(PreprocessingExecutor, 'fit', fit)
    engine = PreprocessingSearchEngine()
    uncached = engine.search(profile, data, rows, targets, num_folds=2, pipeline_cache_max_bytes=0)
    uncached_calls = len(calls)
    calls.clear()
    cached = engine.search(profile, data, rows, targets, num_folds=2)
    assert len(calls) < uncached_calls
    assert max(Counter(calls).values()) == 1
    assert cached.scientific_digest == uncached.scientific_digest
    assert [a.digest for a in cached.oof_prediction_artifacts] == [a.digest for a in uncached.oof_prediction_artifacts]
    # A fresh call, even with the same folds, owns a new cache and refits.
    first_calls = len(calls)
    calls.clear()
    repeat = engine.search(profile, data, rows, targets, num_folds=2)
    assert len(calls) == first_calls
    assert repeat.scientific_digest == cached.scientific_digest


def test_tiny_pipeline_cache_budget_falls_back_to_refitting(monkeypatch):
    from collections import Counter
    data = {'x': [float(i) for i in range(24)]}
    original = PreprocessingExecutor.fit
    calls = []
    def fit(program, *args, **kwargs):
        calls.append((program.digest, kwargs['fold_identity']))
        return original(program, *args, **kwargs)
    monkeypatch.setattr(PreprocessingExecutor, 'fit', fit)
    PreprocessingSearchEngine().search(build_dataset_processing_profile(data), data,
        [f'r{i}' for i in range(24)], [i % 2 for i in range(24)], num_folds=2, pipeline_cache_max_bytes=1)
    assert max(Counter(calls).values()) > 1


def test_preprocessing_search_does_not_swallow_custody_failure(monkeypatch):
    data = {'x': [float(i) for i in range(12)]}
    calls = []
    def fail(*args, **kwargs):
        calls.append(1)
        raise SplitCustodyViolationError('injected invalid partition')
    monkeypatch.setattr(PreprocessingExecutor, 'fit', fail)
    with pytest.raises(SplitCustodyViolationError):
        PreprocessingSearchEngine().search(build_dataset_processing_profile(data), data,
            [f'r{i}' for i in range(12)], [i % 2 for i in range(12)], num_folds=2)
    assert calls == [1]
