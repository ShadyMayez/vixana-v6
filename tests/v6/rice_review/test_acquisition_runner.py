from pathlib import Path
import subprocess
import pytest
from backend.automl.v6.rice_review import acquisition_runner as runner
from backend.automl.v6.rice_review.whole_zip import AUTHORIZATION
from backend.automl.v6.stage2_governance.common import GovernanceError


def test_unauthorized_supervisor_never_launches(monkeypatch):
    monkeypatch.setattr(runner.subprocess,'run',lambda *a,**k:pytest.fail('launched'))
    with pytest.raises(GovernanceError): runner.run_acquisition('not-issued')


@pytest.mark.parametrize('failure',['timeout','failed','oversized_output'])
def test_supervisor_cleans_partial_private_root(monkeypatch,failure):
    observed=[]
    def launch(cmd,**kwargs):
        root=Path(kwargs['cwd'])/cmd[-1]
        observed.append(root)
        (root/'.pending-synthetic').write_bytes(b'synthetic incomplete transfer')
        if failure=='timeout': raise subprocess.TimeoutExpired(cmd,30)
        return subprocess.CompletedProcess(cmd,2 if failure=='failed' else 0,
                    stdout=b'x'*32769 if failure=='oversized_output' else b'{}',stderr=b'')
    monkeypatch.setattr(runner.subprocess,'run',launch)
    with pytest.raises((GovernanceError,subprocess.TimeoutExpired)):
        runner.run_acquisition(AUTHORIZATION)
    assert len(observed)==1 and not observed[0].exists()
