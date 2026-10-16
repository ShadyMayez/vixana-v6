"""Denial before data access; static verification for the forbidden fit API."""
import ast
from pathlib import Path
import pytest
from backend.automl.v6.preprocessing_probe_models import fit_probe_model

@pytest.mark.parametrize('task', ['BINARY','REGRESSION',None])
def test_unauthorized_probe_rejected_before_data_access(task):
    class Trap:
        def __getattribute__(self,name): pytest.fail('denied fit touched input '+name)
    with pytest.raises(PermissionError,match='DIRECT_PROBE_FIT_DISABLED'):
        fit_probe_model(Trap(),task,Trap(),Trap())


def test_modeling_fit_denies_before_compiler_or_spawn():
    source=Path('backend/automl/v6/modeling_executor.py').read_text()
    tree=ast.parse(source)
    cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='ModelingExecutor')
    method=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='fit')
    assert isinstance(method.body[0],ast.Expr) # docstring
    assert isinstance(method.body[1],ast.Raise)
    assert method.body[1].exc.func.id=='PermissionError'


def test_production_callers_supply_corrected_contracts():
    # Source proof supplements vector tests: the actual caller supplies the fields.
    source=Path('backend/automl/v6/deterministic_coordinator.py').read_text()
    tree=ast.parse(source)
    calls=[n for n in ast.walk(tree) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and ast.unparse(n.func)=='transformation_pipeline.fit']
    assert len(calls)==1
    assert {'search_membership','excluded_rows'} <= {k.arg for k in calls[0].keywords}
    runner=Path('scripts/run_d3_bounded_controller_native_qualification.py').read_text()
    assert runner.count('prediction_vectors(ev_rec.worker_predictions, ev_rec.class_order)')==1
    assert 'y_pred=tuple(ev_rec.worker_predictions)' not in runner
