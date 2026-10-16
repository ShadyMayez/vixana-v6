"""Exercise real transformation bridge with a no-fit preprocessing sink."""
from dataclasses import replace
from types import SimpleNamespace
import pytest
from backend.automl.v6 import data_transformation_pipeline as pipeline
from backend.automl.v6.lineage import RowSetIdentity
from backend.automl.v6.preprocessing_programs import PreprocessingProgram
from tests.v6.test_gate4_feature_programs import fitted_frequency_fixture


def bridge(monkeypatch, **changes):
    _, artifact, evaluation, request, state = fitted_frequency_fixture()
    # No estimator/preprocessor fit. Observe the real feature bridge output.
    observed = []
    def capture(**kw):
        observed.append(kw['train_data'])
        return SimpleNamespace(transform=lambda data: data)
    monkeypatch.setattr(pipeline.PreprocessingExecutor, 'fit', capture)
    spec = pipeline.FeatureViewSpec('frequency', False, artifact.program,
        __import__('tests.v6.gate4_fixtures', fromlist=['feature_schema']).feature_schema(), artifact)
    plan = pipeline.DataTransformationPipeline('test', spec, PreprocessingProgram('empty'))
    kw = dict(train_data={'segment':['a','b']}, seed=1, training_partition_digest='a'*64,
        train_row_ids=('f1','f2'), search_membership=request.search_membership, excluded_rows=state.excluded_rows)
    kw.update(changes)
    return plan.fit(**kw), observed, evaluation


def test_fitted_feature_train_and_validation_bridge(monkeypatch):
    fitted, observed, evaluation = bridge(monkeypatch)
    col = 'eng_'+fitted.feature_view_spec.feature_program.program_id
    assert observed[0][col] == [.5,.5]
    assert fitted.transform({'segment':['a','b']}, row_ids=('f1','f2'))[col] == [.5,.5]
    assert fitted.transform({'segment':['a','b','unseen']}, row_ids=evaluation.row_ids)[col] == [.5,.5,None]

@pytest.mark.parametrize('changes', [dict(excluded_rows=None),dict(excluded_rows=RowSetIdentity.from_rows(('f1',))),dict(search_membership=RowSetIdentity.from_rows(('f1','f2')))])
def test_fitted_feature_rejects_bad_fold_custody(monkeypatch,changes):
    with pytest.raises((ValueError, pipeline.TransformationPipelineError)):
        bridge(monkeypatch,**changes)


def test_fitted_feature_rejects_mixed_transform_membership(monkeypatch):
    fitted,_,evaluation=bridge(monkeypatch)
    with pytest.raises((ValueError,pipeline.TransformationPipelineError)):
        fitted.transform({'segment':['a','b']},row_ids=('f1',evaluation.row_ids[0]))
