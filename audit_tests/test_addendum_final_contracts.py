import dataclasses
import numpy as np
import pytest
from backend.automl.v6.preprocessing_executor import FittedPreprocessingPipeline, MaterializedFeatureView
from backend.automl.v6.preprocessing_programs import PreprocessingProgram
from backend.automl.v6.modeling_search import ModelCandidate
from backend.automl.v6.deterministic_coordinator import _validate_native_views
from backend.automl.v6.contracts import TaskType, MetricDirection
from backend.automl.v6.scientific_integrity import ScientificIntegrityError


def state(stats):
    return FittedPreprocessingPipeline(pipeline_id='test', program=PreprocessingProgram('test'),
        input_columns=('x',),dropped_columns=frozenset(),numeric_columns=('x',),categorical_columns=(),text_columns=(),
        fitted_numeric_transformers=({'op_id':'NUMERIC_IMPUTE_MEDIAN','medians':stats,'indicator_cols':()},),
        fitted_categorical_transformers=(),fitted_global_transformers=(),output_feature_names=('x',),
        feature_lineage=(),branch_provenance={},native_categorical_columns=(),native_categorical_indices=(),
        categorical_vocabularies={},is_sparse_output=False,training_partition_digest='a'*64,seed=1)


def test_learned_state_identity_binds_actual_statistics():
    a,b=state({'x':1.}),state({'x':2.})
    assert a.digest==b.digest # specification identity deliberately remains unchanged
    assert a.state_digest!=b.state_digest
    assert a.transform({"x":[None,3.]}).to_dense_matrix().tolist()==[[1.],[3.]]
    assert b.transform({"x":[None,3.]}).to_dense_matrix().tolist()==[[2.],[3.]]
    assert a.state_digest==state({'x':1.}).state_digest
    assert state(np.array([1.,2.])).state_digest != state(np.array([2.,1.])).state_digest

@pytest.mark.parametrize('stats',[float('nan'),np.array([float('inf')]),np.array([object()],dtype=object),object()])
def test_learned_state_rejects_nonfinite_or_opaque_objects(stats):
    with pytest.raises(ValueError):_ = state(stats).state_digest


def view():
    return MaterializedFeatureView(row_count=2,feature_count=1,is_sparse=False,dtype='float64',feature_names=('x',),
        dense_matrix=np.array([[0.],[1.]]),sparse_matrix=None,estimated_memory_bytes=16,actual_memory_bytes=16,
        feature_lineage=(),branch_provenance={},native_categorical_columns=(),native_categorical_indices=(),
        categorical_vocabularies={},program_digest='a'*64,pipeline_digest='b'*64)


def validate(a,b,limit=192*1024*1024):
    candidate=ModelCandidate(candidate_id='test',learner_id='logistic_regression',preprocessing_recipe_digest='a'*64,
        hyperparameters={},seed=1,task_type=TaskType.BINARY)
    _validate_native_views(candidate,a,b,task_type=TaskType.BINARY,metric_name='accuracy',
        metric_direction=MetricDirection.MAXIMIZE,class_labels=('cat','dog'),target_column='y',memory_limit=limit)


def test_native_materialized_view_compiler_positive():
    validate(view(),view())

@pytest.mark.parametrize('mutation',['recipe','categorical','schema','memory'])
def test_native_materialized_view_compiler_refuses_incompatibility(mutation):
    a,b=view(),view();limit=192*1024*1024
    if mutation=='recipe':a=dataclasses.replace(a,program_digest='c'*64)
    if mutation=='categorical':
        a=dataclasses.replace(a,native_categorical_columns=('x',),native_categorical_indices=(0,));b=a
    if mutation=='schema':b=dataclasses.replace(b,feature_names=('z',))
    if mutation=='memory':limit=1
    with pytest.raises(ScientificIntegrityError):validate(a,b,limit)
